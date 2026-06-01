# custom_make_for_shortfall/models/mrp_production.py
from odoo import models, fields, api, _
from odoo.tools import float_is_zero, float_compare, float_round
import logging

_logger = logging.getLogger(__name__)

class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    sale_order_id = fields.Many2one('sale.order', string='Source SO', readonly=True, copy=False, index=True)
    parent_mo_id = fields.Many2one('mrp.production', string='Parent MO', readonly=True, copy=False, index=True)
    child_mo_ids = fields.One2many('mrp.production', 'parent_mo_id', string='Child MOs')
    child_mo_count = fields.Integer(string="Child MO Count", compute='_compute_child_mo_count')
    job_order = fields.Char(string="Job Order")
    job_order_id = fields.Many2one('job.order', string="Job Order", copy=True, index=True)

    @api.depends('child_mo_ids')
    def _compute_child_mo_count(self):
        for mo in self:
            mo.child_mo_count = len(mo.child_mo_ids)

    def action_view_source_so(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.sale_order_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_parent_mo(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'mrp.production', 'res_id': self.parent_mo_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_child_mos(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': 'Child MOs', 'res_model': 'mrp.production',
            'view_mode': 'tree,form', 'domain': [('id', 'in', self.child_mo_ids.ids)],
            'context': {'default_parent_mo_id': self.id}
        }

    # -------------------------------------------------------------------------
    # SMART REPLENISH LOGIC (WRITE TRIGGER)
    # -------------------------------------------------------------------------
    def write(self, vals):
        res = super(MrpProduction, self).write(vals)
        if self.env.context.get('skip_replenish_trigger'):
            return res

        for mo in self:
            if mo.state in ['confirmed', 'progress'] and 'move_raw_ids' in vals:
                if hasattr(mo.company_id, 'enable_mto_shortfall_so') and mo.sale_order_id and not mo.company_id.enable_mto_shortfall_so:
                    continue
                _logger.info("BATCH REPLENISH: Triggered by write on MO %s", mo.name)
                mo._check_and_replenish_components()
        return res

    def action_confirm(self):
        # 0. THE PRE-MERGE STRATEGY
        for mo in self:
            if mo.state == 'draft':
                moves_by_key = {}
                moves_to_unlink = self.env['stock.move']
                for move in mo.move_raw_ids:
                    key = (move.product_id.id, move.product_uom.id)
                    if key in moves_by_key:
                        master_move = moves_by_key[key]
                        master_move.product_uom_qty += move.product_uom_qty
                        moves_to_unlink |= move
                    else:
                        moves_by_key[key] = move
                if moves_to_unlink:
                    moves_to_unlink.unlink()

        # 1. BUNGKAM AUTO-ASSIGN ODOO
        ctx = dict(
            self.env.context,
            skip_replenish_trigger=True,
            mail_notrack=True,
            tracking_disable=True,
            mrp_skip_assign=True
        )
        res = super(MrpProduction, self.with_context(ctx)).action_confirm()

        # 2. PANGGIL RADAR
        self.env.invalidate_all()
        for mo in self:
            if hasattr(mo.company_id, 'enable_mto_shortfall_so') and mo.sale_order_id and not mo.company_id.enable_mto_shortfall_so:
                continue

            mo_clean = self.env['mrp.production'].browse(mo.id)
            final_moves = self.env['stock.move'].search([
                ('raw_material_production_id', '=', mo_clean.id),
                ('state', 'not in', ('done', 'cancel'))
            ]).filtered(lambda m: m.product_id.type == 'product')

            mo_clean._check_and_replenish_components(moves_override=final_moves)

        return res

    def _action_assign(self):
        if self.env.context.get('mrp_skip_assign'):
            return True
        return super(MrpProduction, self)._action_assign()

    # -------------------------------------------------------------------------
    # MANUAL BUTTONS
    # -------------------------------------------------------------------------
    def action_generate_draft_mo(self):
        for mo in self:
            if mo.state != 'draft': continue
            moves = mo.move_raw_ids.filtered(lambda m: m.product_id.type == 'product')
            child_count = 0
            for move in moves:
                bom_dict = self.env['mrp.bom']._bom_find(move.product_id, company_id=mo.company_id.id, bom_type='normal')
                bom = bom_dict.get(move.product_id) if isinstance(bom_dict, dict) else bom_dict
                if bom:
                    child_mo = self.env['mrp.production'].create({
                        'product_id': move.product_id.id, 'product_uom_id': move.product_uom.id,
                        'product_qty': move.product_uom_qty, 'bom_id': bom.id,
                        'picking_type_id': bom.picking_type_id.id, 'origin': mo.name,
                        'company_id': mo.company_id.id, 'parent_mo_id': mo.id,
                        'sale_order_id': mo.sale_order_id.id, 'job_order_id': mo.job_order_id.id,
                    })
                    child_count += 1
                    move.write({'procure_method': 'make_to_stock'})
            if child_count > 0:
                mo.message_post(body=f"✅ {child_count} Draft Child MOs di-generate manual untuk Production Planning.")
        return True

    def action_manual_replenish(self):
        for mo in self:
            mo._check_and_replenish_components()
            mo.message_post(body="Logika Replenish (Batch Mode) dijalankan secara Manual.")
        return True
        
    def action_auto_assign_lots(self):
        self._precision_action_assign()
        return True

    # -------------------------------------------------------------------------
    # MODULE 1: THE PRECISION ASSIGN (ANTI-KANIBALISME)
    # -------------------------------------------------------------------------
    def _precision_action_assign(self):
        for mo in self:
            valid_moves = self.env['stock.move'].search([
                ('raw_material_production_id', '=', mo.id),
                ('state', 'not in', ('done', 'cancel'))
            ]).filtered(lambda m: m.product_id.type == 'product')
            
            if not valid_moves: continue
            
            quants_meja = self.env['stock.quant'].search([
                ('product_id', 'in', valid_moves.mapped('product_id.id')),
                ('location_id', 'in', valid_moves.mapped('location_id.id')),
            ], order='lot_id desc, in_date asc')
            
            qm_dict = {}
            for q in quants_meja:
                key = (q.product_id.id, q.location_id.id)
                qm_dict.setdefault(key, []).append(q)
                
            for move in valid_moves:
                rounding = move.product_uom.rounding
                butuh = float_round(move.product_uom_qty, precision_rounding=rounding)
                dapat = float_round(move.reserved_availability, precision_rounding=rounding)
                kurang = float_round(butuh - dapat, precision_rounding=rounding)
                
                if kurang > 0:
                    my_quants = qm_dict.get((move.product_id.id, move.location_id.id), [])
                    for quant in my_quants:
                        if kurang <= 0: break
                        free_qty_base = quant.quantity - quant.reserved_quantity
                        if free_qty_base <= 0: continue
                            
                        free_qty_move_uom = move.product_id.uom_id._compute_quantity(free_qty_base, move.product_uom)
                        free_qty_bersih = float_round(free_qty_move_uom, precision_rounding=rounding)
                        
                        if free_qty_bersih > 0:
                            take_qty = min(free_qty_bersih, kurang)
                            try:
                                move._update_reserved_quantity(kurang, take_qty, move.location_id, lot_id=quant.lot_id, strict=False)
                                kurang = float_round(kurang - take_qty, precision_rounding=rounding)
                            except Exception as e:
                                pass
                                
            valid_moves._compute_reserved_availability()

    # -------------------------------------------------------------------------
    # MODULE 2: CORE REPLENISH FUNCTION (SPB & PR RADAR)
    # -------------------------------------------------------------------------
    def _check_and_replenish_components(self, moves_override=None):
        self.ensure_one()

        if moves_override is not None:
            moves = moves_override
        else:
            moves = self.env['stock.move'].search([
                ('raw_material_production_id', '=', self.id),
                ('state', 'not in', ('done', 'cancel'))
            ]).filtered(lambda m: m.product_id.type == 'product')

        if not moves:
            return True

        self._precision_action_assign()

        product_ids = moves.mapped('product_id.id')
        job_order_id = self.job_order_id.id if hasattr(self, 'job_order_id') else False
        company = self.company_id
        warehouse = self.picking_type_id.warehouse_id

        # =====================================================================
        # SETUP MANY2MANY MULTI-SPB & FALLBACK
        # =====================================================================
        allowed_spbs = self.picking_type_id.shortfall_spb_type_ids
        fallback_spb_type = allowed_spbs[0] if allowed_spbs else False
        
        # Buat kamus pemetaan dari Many2many: {Gudang_Asal_ID: Tipe_SPB}
        mapping_dict = {}
        for spb in allowed_spbs:
            if spb.default_location_src_id:
                mapping_dict[spb.default_location_src_id.id] = spb

        # =====================================================================
        # BULK FETCHING AREA
        # =====================================================================
        all_internal_pickings = self.env['stock.picking'].search([
            ('origin', '=', self.name),
            ('state', 'not in', ('done', 'cancel')),
            ('picking_type_id.code', '=', 'internal')
        ])
        
        active_otw_moves = self.env['stock.move'].search([
            ('picking_id.origin', '=', self.name),
            ('picking_id', 'not in', all_internal_pickings.ids),
            ('state', 'not in', ('done', 'cancel', 'draft')),
            ('product_id', 'in', product_ids)
        ])
        otw_dict = {}
        for m in active_otw_moves:
            key = (m.product_id.id, m.picking_id.location_dest_id.id)
            otw_dict[key] = otw_dict.get(key, 0.0) + m.product_uom_qty

        policy = company.shortfall_location_policy or 'blacklist'
        policy_locs = company.shortfall_location_ids.ids
        domain_quant = [
            ('product_id', 'in', product_ids),
            ('location_id.usage', '=', 'internal') 
        ]
        if policy == 'whitelist' and policy_locs:
            domain_quant.append(('location_id', 'child_of', policy_locs))
        elif policy == 'blacklist' and policy_locs:
            domain_quant.extend(['!', ('location_id', 'child_of', policy_locs)])
            
        all_quants = self.env['stock.quant'].search(domain_quant, order='in_date asc')
        quants_by_product = {}
        for q in all_quants:
            quants_by_product.setdefault(q.product_id.id, []).append(q)

        pr_lines = self.env['purchase.request.line'].search([
            ('origin', '=', self.name), 
            ('request_id.state', 'not in', ['rejected', 'done'])
        ])
        map_pr_lines_obj = {line.product_id.id: line for line in pr_lines}
        existing_pr = self.env['purchase.request'].sudo().search([('origin', '=', self.name), ('state', 'not in', ['rejected', 'done'])], limit=1)

        # =====================================================================
        # RADAR LOGIC
        # =====================================================================
        lines_to_create = []
        lines_to_update = {}
        lines_to_delete = []
        spb_lines_dict = {}
        mo_group_id = self.procurement_group_id.id if hasattr(self, 'procurement_group_id') and self.procurement_group_id else False

        for move in moves:
            pid = move.product_id.id
            rounding = move.product_uom.rounding
            required_qty = move.product_uom_qty
            pre_prod_loc_id = move.location_id.id

            sudah_di_reserve = float_round(move.reserved_availability, precision_rounding=rounding)
            kekurangan_di_meja = float_round(required_qty - sudah_di_reserve, precision_rounding=rounding)

            if kekurangan_di_meja > 0:
                on_the_way_fisik = otw_dict.get((pid, pre_prod_loc_id), 0.0)
                on_the_way = float_round(on_the_way_fisik, precision_rounding=rounding)
                kurang_net = float_round(kekurangan_di_meja - on_the_way, precision_rounding=rounding)

                if kurang_net > 0:
                    sisa_kurang_spb = kurang_net
                    total_bisa_ditarik = 0.0

                    quants_for_pid = [q for q in quants_by_product.get(pid, []) if q.location_id.id != pre_prod_loc_id]

                    for quant in quants_for_pid:
                        if sisa_kurang_spb <= 0: break
                        free_qty_base = quant.quantity - quant.reserved_quantity
                        if free_qty_base <= 0: continue

                        free_qty_uom = move.product_id.uom_id._compute_quantity(free_qty_base, move.product_uom)
                        take_qty = float_round(min(sisa_kurang_spb, free_qty_uom), precision_rounding=rounding)

                        if take_qty > 0:
                            key = (pid, quant.location_id.id, pre_prod_loc_id)
                            if key not in spb_lines_dict:
                                spb_lines_dict[key] = {
                                    'qty': 0.0, 'uom_id': move.product_uom.id,
                                    'name': move.product_id.display_name, 'move_dest_ids': []
                                }
                            spb_lines_dict[key]['qty'] += take_qty
                            if move.id not in spb_lines_dict[key]['move_dest_ids']:
                                spb_lines_dict[key]['move_dest_ids'].append(move.id)

                            sisa_kurang_spb -= take_qty
                            total_bisa_ditarik += take_qty

                    # PAKSA BIKIN SPB MESKIPUN STOK KOSONG (GUNAKAN LOKASI DEFAULT DARI FALLBACK)
                    if sisa_kurang_spb > 0:
                        default_src_loc_id = fallback_spb_type.default_location_src_id.id if fallback_spb_type and fallback_spb_type.default_location_src_id else warehouse.lot_stock_id.id
                        key = (pid, default_src_loc_id, pre_prod_loc_id)
                        if key not in spb_lines_dict:
                            spb_lines_dict[key] = {
                                'qty': 0.0, 'uom_id': move.product_uom.id,
                                'name': move.product_id.display_name, 'move_dest_ids': []
                            }
                        spb_lines_dict[key]['qty'] += sisa_kurang_spb
                        if move.id not in spb_lines_dict[key]['move_dest_ids']:
                            spb_lines_dict[key]['move_dest_ids'].append(move.id)

                    net_shortfall_needed = float_round(kurang_net - total_bisa_ditarik, precision_rounding=rounding)
                    if float_compare(net_shortfall_needed, 0.0, precision_rounding=rounding) <= 0:
                        net_shortfall_needed = 0.0

                    target_line = map_pr_lines_obj.get(pid)
                    if target_line:
                        current_pr_qty = target_line.product_qty
                        if net_shortfall_needed > 0:
                            if target_line.request_id.state == 'draft' and float_compare(current_pr_qty, net_shortfall_needed, precision_rounding=rounding) != 0:
                                lines_to_update[target_line.id] = net_shortfall_needed
                        else:
                            if target_line.request_id.state == 'draft':
                                lines_to_delete.append(target_line.id)
                    else:
                        if net_shortfall_needed > 0 and move.product_id.detailed_type == 'product':
                            lines_to_create.append((0, 0, {
                                'product_id': pid, 'product_qty': net_shortfall_needed,
                                'product_uom_id': move.product_uom.id, 'name': move.product_id.display_name,
                            }))

        # =========================================================
        # TAHAP 3: EKSEKUSI PEMBUATAN DOKUMEN SPB (MULTI-WAREHOUSE)
        # =========================================================
        ctx_quiet = dict(self.env.context, tracking_disable=True, mail_notrack=True)

        spb_grouped_by_route = {}
        for (pid, src_loc_id, dest_loc_id), vals in spb_lines_dict.items():
            route_key = (src_loc_id, dest_loc_id)
            if route_key not in spb_grouped_by_route:
                spb_grouped_by_route[route_key] = []
            spb_grouped_by_route[route_key].append((pid, src_loc_id, dest_loc_id, vals))

        used_picking_ids = []

        for (src_loc, dest_loc), route_lines in spb_grouped_by_route.items():
            # CARI TIPE SPB YANG COCOK, JIKA TIDAK ADA GUNAKAN FALLBACK (URUTAN PERTAMA DI MANY2MANY)
            current_spb_type = mapping_dict.get(src_loc, fallback_spb_type)
            if not current_spb_type:
                continue

            target_pick = all_internal_pickings.filtered(
                lambda p: p.location_id.id == src_loc and 
                          p.location_dest_id.id == dest_loc and 
                          p.picking_type_id.id == current_spb_type.id
            )

            if target_pick:
                target_pick = target_pick[0]
                used_picking_ids.append(target_pick.id)
                existing_moves = target_pick.move_ids

                route_dict = {(p_id, s_id, d_id): v for p_id, s_id, d_id, v in route_lines}

                for move_spb in existing_moves:
                    key = (move_spb.product_id.id, move_spb.location_id.id, move_spb.location_dest_id.id)
                    if key in route_dict:
                        target_qty = route_dict[key]['qty']
                        if float_compare(move_spb.product_uom_qty, target_qty, precision_rounding=move_spb.product_uom.rounding) != 0:
                            move_spb.sudo().with_context(ctx_quiet).write({'product_uom_qty': target_qty})

                        move_spb.sudo().with_context(ctx_quiet).write({'move_dest_ids': [(4, mid) for mid in route_dict[key]['move_dest_ids']]})
                        del route_dict[key]
                    else:
                        move_spb.sudo().with_context(ctx_quiet).write({'product_uom_qty': 0})

                moves_to_create = []
                for key, vals in route_dict.items():
                    moves_to_create.append((0, 0, {
                        'name': vals['name'], 'product_id': key[0],
                        'product_uom_qty': vals['qty'], 'product_uom': vals['uom_id'],
                        'location_id': src_loc, 'location_dest_id': dest_loc,
                        'origin': self.name, 'move_dest_ids': [(4, mid) for mid in vals['move_dest_ids']],
                        'group_id': mo_group_id,
                    }))

                if moves_to_create:
                    target_pick.sudo().with_context(ctx_quiet).write({'move_ids_without_package': moves_to_create})
                target_pick.action_confirm()

            else:
                moves_to_transfer = []
                for p_id, s_id, d_id, vals in route_lines:
                    moves_to_transfer.append((0, 0, {
                        'name': vals['name'], 'product_id': p_id,
                        'product_uom_qty': vals['qty'], 'product_uom': vals['uom_id'],
                        'location_id': src_loc, 'location_dest_id': dest_loc,
                        'origin': self.name, 'move_dest_ids': [(4, mid) for mid in vals['move_dest_ids']],
                        'group_id': mo_group_id,
                    }))

                spb_vals = {
                    'picking_type_id': current_spb_type.id,
                    'location_id': src_loc,
                    'location_dest_id': dest_loc,
                    'origin': self.name, 'move_ids_without_package': moves_to_transfer,
                    'group_id': mo_group_id,
                }
                if job_order_id: spb_vals['job_order_id'] = job_order_id

                spb = self.env['stock.picking'].sudo().create(spb_vals)
                spb.action_confirm()
                used_picking_ids.append(spb.id)

        unused_pickings = all_internal_pickings.filtered(lambda p: p.id not in used_picking_ids)
        for pick in unused_pickings:
            for move in pick.move_ids:
                move.sudo().with_context(ctx_quiet).write({'product_uom_qty': 0})

        # Update PR Docs
        if lines_to_update:
            for lid, qty in lines_to_update.items():
                self.env['purchase.request.line'].browse(lid).sudo().write({'product_qty': qty})
        if lines_to_delete:
            self.env['purchase.request.line'].browse(lines_to_delete).sudo().unlink()
        if lines_to_create:
            if existing_pr:
                existing_pr.sudo().write({'line_ids': lines_to_create})
            else:
                pr_vals = {
                    'requested_by': self.env.user.id, 'origin': self.name,
                    'description': f"Auto PR for MO {self.name}", 'line_ids': lines_to_create,
                }
                if job_order_id: pr_vals['job_order_id'] = job_order_id
                self.env['purchase.request'].sudo().create(pr_vals)

        return True

    # -------------------------------------------------------------------------
    # UTILS (Reset Logic)
    # -------------------------------------------------------------------------
    def action_force_reset_to_progress(self):
        for mo in self:
            if mo.state != 'to_close': continue
            mo.qty_producing = 0.0
            for move in mo.move_raw_ids:
                move.quantity_done = 0.0
                for line in move.move_line_ids: line.qty_done = 0.0
            try: mo.do_unreserve()
            except: pass
            mo.write({'state': 'confirmed'})
        return True

    def action_reset_to_draft(self):
        for production in self:
            if production.state != 'cancel':
                continue
            production.write({'state': 'draft', 'qty_producing': 0.0})

            linked_pickings = self.env['stock.picking'].search([
                ('origin', '=', production.name),
                ('state', 'not in', ['done', 'cancel'])
            ])
            if linked_pickings:
                linked_pickings.mapped('move_ids').write({'move_dest_ids': [(5,0,0)]})
                linked_pickings.action_cancel()

            all_moves = production.move_raw_ids | production.move_finished_ids
            for move in all_moves:
                if move.state == 'cancel':
                    try: move.sudo().unlink()
                    except: move.sudo().write({'raw_material_production_id': False, 'production_id': False})

            production.message_post(body="🔄 MO telah di-reset kembali ke Draft. Semua SPB lama otomatis dibatalkan.")
        return True

class MrpImmediateProduction(models.TransientModel):
    _inherit = 'mrp.immediate.production'

    def process(self):
        for immediate_line in self.immediate_production_line_ids:
            mo = immediate_line.production_id
            for move in mo.move_raw_ids.filtered(lambda m: m.has_tracking != 'none' and m.state not in ('done', 'cancel')):
                for move_line in move.move_line_ids:
                    if move_line.lot_id and move_line.qty_done == 0:
                        move_line.qty_done = move_line.reserved_uom_qty

        return super(MrpImmediateProduction, self).process()
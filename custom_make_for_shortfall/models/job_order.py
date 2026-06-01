# custom_make_for_shortfall/models/job_order.py
from odoo import models, fields, api

class JobOrder(models.Model):
    _name = 'job.order'
    _description = 'Job Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(
        string='Job Order Name',
        required=True,
        copy=False,
        index=True,
        default=lambda self: self.env['ir.sequence'].next_by_code('job.order') or 'New'
    )
    source_document = fields.Reference(
        selection=[
            ('sale.order', 'Sales Order'),
            ('mrp.production', 'Manufacturing Order')
        ],
        string="Source Document",
        readonly=True,
    )
    description = fields.Text(string='Job Detailed Description')
    sale_order_ids = fields.One2many('sale.order', 'job_order_id', string='Sales Orders')
    production_ids = fields.One2many('mrp.production', 'job_order_id', string='Manufacturing Orders')
    purchase_request_ids = fields.One2many('purchase.request', 'job_order_id', string='Purchase Requests')
    picking_ids = fields.One2many('stock.picking', 'job_order_id', string='Transfers')
    cost_production_line_ids = fields.One2many(
        'job.order.cost.line', 
        'job_order_id', 
        string='Cost Production Lines'
    )

    def _build_display_lines(self, mo, all_mos, level=0):
        lines = []
        
        # 1. Siapkan kerangka baris untuk Produk (FG / WIP)
        product_line = {
            'product_id': mo.product_id.id,
            'bom_qty': mo.product_qty,
            'consumed_qty': mo.qty_produced,
            'raw_product_cost': 0.0, # Akan diisi dari hasil pembagian total cost
            'real_cost': 0.0,        # Akan diisi hasil roll-up sum
            'level': level,
            'is_extra_item': False,
        }
        lines.append(product_line)

        total_real_cost = 0.0

        # Filter Sub-assembly
        child_mos = all_mos.filtered(lambda m: m.parent_mo_id == mo)
        sub_assembly_product_ids = child_mos.mapped('product_id.id')
        
        # 2. Eksekusi Raw Materials & hitung cost-nya
        raw_materials = mo.move_raw_ids.filtered(lambda m: m.product_id.id not in sub_assembly_product_ids)
        for move in raw_materials:
            is_extra_item = not bool(move.bom_line_id)
            bom_qty = 0.0 if is_extra_item else move.product_uom_qty
            consumed_qty = move.quantity_done
            
            # --- PERBAIKAN PENGAMBILAN NILAI COST ---
            # Kita cek apakah Odoo sudah membuat jurnal valuasi (biasanya setelah MO di-mark as done)
            if hasattr(move, 'stock_valuation_layer_ids') and move.stock_valuation_layer_ids:
                # Odoo 13 ke atas: Tarik total nilai dari Valuation Layer
                # Nilainya minus karena barang keluar (dikonsumsi), jadi kita pakai abs()
                line_real_cost = abs(sum(move.stock_valuation_layer_ids.mapped('value')))
                
                # Hitung mundur unit cost-nya (Real Cost / Qty) agar presisi sampai ke desimal
                unit_cost = line_real_cost / consumed_qty if consumed_qty > 0 else 0.0
            
            elif hasattr(move, 'value') and move.value:
                # Odoo 12: Valuation langsung disimpan di dalam move.value
                line_real_cost = abs(move.value)
                unit_cost = line_real_cost / consumed_qty if consumed_qty > 0 else 0.0
                
            else:
                # Fallback: Jika MO belum selesai / produk tidak punya valuasi otomatis
                unit_cost = move.product_id.standard_price
                line_real_cost = consumed_qty * unit_cost
            # ----------------------------------------

            total_real_cost += line_real_cost

            lines.append({
                'product_id': move.product_id.id,
                'bom_qty': bom_qty,
                'consumed_qty': consumed_qty,
                'raw_product_cost': unit_cost,      # Sekarang menampilkan HPP riil per unit
                'real_cost': line_real_cost,        # Total Nilai riil yang terpotong dari gudang
                'level': level + 1,
                'is_extra_item': is_extra_item,
            })
        
        # 3. Panggilan rekursif untuk menjumlahkan cost dari Sub-assembly (WIP)
        for child_mo in child_mos:
            child_lines, child_cost = self._build_display_lines(child_mo, all_mos, level + 1)
            total_real_cost += child_cost
            lines.extend(child_lines)
            
        # 4. Update nilai hasil penjumlahan ke baris FG/WIP
        product_line['real_cost'] = total_real_cost
        if product_line['consumed_qty']:
            # Hitung rata-rata harga satuan produk jadi/WIP-nya
            product_line['raw_product_cost'] = total_real_cost / product_line['consumed_qty']
        
        # Kembalikan baris list beserta total biayanya untuk level di atasnya
        return lines, total_real_cost

    def action_calculate_production_cost(self):
        self.ensure_one()
        self.cost_production_line_ids.unlink()

        all_mos = self.sudo().production_ids
        if not all_mos:
            return True

        lines_to_display = []
        top_level_mos = all_mos.filtered(lambda mo: not mo.parent_mo_id)
        
        for mo in top_level_mos:
            # Panggil fungsi rekursif yang baru, tapi kita hanya ambil 'lines'-nya saja (index 0)
            mo_lines, _total_mo_cost = self._build_display_lines(mo, all_mos)
            lines_to_display.extend(mo_lines)

        # Create records untuk view
        vals_list = []
        for seq, line in enumerate(lines_to_display):
            vals = line.copy()
            vals['job_order_id'] = self.id
            vals['sequence'] = seq
            vals_list.append((0, 0, vals))
            
        if vals_list:
            self.write({'cost_production_line_ids': vals_list})
        
        return True
    
# --- EXTRA OKE ---
class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def unlink(self):
        for record in self:
            ref_string = f'sale.order,{record.id}'
            linked_jobs = self.env['job.order'].sudo().search([
                ('source_document', '=', ref_string)
            ])
            if linked_jobs:
                linked_jobs.write({'source_document': False})
        return super(SaleOrder, self).unlink()


class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    def unlink(self):
        for record in self:
            ref_string = f'mrp.production,{record.id}'
            linked_jobs = self.env['job.order'].sudo().search([
                ('source_document', '=', ref_string)
            ])
            if linked_jobs:
                linked_jobs.write({'source_document': False})
        return super(MrpProduction, self).unlink()
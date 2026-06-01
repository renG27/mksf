# custom_make_for_shortfall/models/stock_move.py
from odoo import models, api
from collections import namedtuple
import logging

_logger = logging.getLogger(__name__)

Procurement = namedtuple('Procurement', ['product_id', 'product_qty', 'product_uom', 'location_id', 'name', 'origin', 'company_id', 'values'])

class StockMove(models.Model):
    _inherit = 'stock.move'

    def _create_extra_procurements(self, move_delta_pairs):
        procurements = []
        for move, delta in move_delta_pairs:
            mo = move.raw_material_production_id
            values = {
                'warehouse_id': move.warehouse_id or mo.picking_type_id.warehouse_id,
                'group_id': move.group_id or mo.procurement_group_id,
                'date_planned': move.date,
                'route_ids': move.route_ids,
            }
            procurement = Procurement(
                move.product_id, delta, move.product_uom, move.location_id, 
                f"{mo.name}: Extra", mo.name, mo.company_id, values
            )
            procurements.append(procurement)

        if procurements:
            self.env['procurement.group'].run(procurements)

    @api.model_create_multi
    def create(self, vals_list):
        # 🔥 EARLY EXIT: Jika dipanggil dari action_confirm MO, jangan lakukan apapun!
        if self.env.context.get('skip_replenish_trigger'):
            return super(StockMove, self).create(vals_list)

        moves = super(StockMove, self).create(vals_list)
        
        move_delta_pairs = []
        mos_to_replenish = self.env['mrp.production']
        
        for move in moves.exists():
            if move.raw_material_production_id:
                mo = move.raw_material_production_id
                if mo.state in ['confirmed', 'progress']:
                    mos_to_replenish |= mo
                    move_delta_pairs.append((move, move.product_uom_qty))
        
        for mo in mos_to_replenish:
            mo._check_and_replenish_components()
            
        if move_delta_pairs and hasattr(self, '_create_extra_procurements'):
            self._create_extra_procurements(move_delta_pairs)
            
        return moves

    def write(self, vals):
        # 🔥 EARLY EXIT: Jika dipanggil dari action_confirm MO, JANGAN BACA QTY LAMA!
        # Ini adalah kunci untuk mencegah Odoo membaca cache yang akan dihapusnya sendiri.
        if self.env.context.get('skip_replenish_trigger'):
            return super(StockMove, self).write(vals)

        old_qtys = {move.id: move.product_uom_qty for move in self}
        res = super(StockMove, self).write(vals)

        if 'product_uom_qty' in vals:
            move_delta_pairs = []
            mos_to_replenish = self.env['mrp.production']
            
            for move in self.exists():
                if move.raw_material_production_id:
                    mo = move.raw_material_production_id
                    if mo.state in ['confirmed', 'progress']:
                        mos_to_replenish |= mo
                        new_qty = move.product_uom_qty
                        old_qty = old_qtys.get(move.id, new_qty)
                        delta = new_qty - old_qty
                        
                        if delta > 0:
                            move_delta_pairs.append((move, delta))

            for mo in mos_to_replenish:
                mo._check_and_replenish_components()

            if move_delta_pairs and hasattr(self, '_create_extra_procurements'):
                self._create_extra_procurements(move_delta_pairs)
                for move, _ in move_delta_pairs:
                     move.raw_material_production_id.action_assign()

        return res
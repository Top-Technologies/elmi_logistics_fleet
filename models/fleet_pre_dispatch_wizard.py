# -*- coding: utf-8 -*-
from odoo import models, fields, api, _


class FleetPreDispatchWizard(models.TransientModel):
    _name = 'fleet.pre.dispatch.wizard'
    _description = 'Pre-Dispatch Fuel & Per-Diem Prompt'

    trip_id = fields.Many2one('top.fleet.trip', string='Fleet Trip (TWO)')
    mdo_id = fields.Many2one('top.machinery.deployment.order', string='Machinery Deployment (MDO)')

    has_fuel_request = fields.Boolean(string='Fuel Request Exists', readonly=True)
    has_perdiem_request = fields.Boolean(string='Per-Diem Request Exists', readonly=True)

    raise_fuel_request = fields.Boolean(
        string='Raise Fuel Request',
        default=False,
        help='Create a Fuel Request for this order before dispatching',
    )
    estimated_fuel_liters = fields.Float(
        string='Estimated Fuel (Liters)',
        digits=(10, 2),
    )
    emergency_buffer_pct = fields.Float(
        string='Emergency Buffer (%)',
        default=0.0,
    )

    raise_perdiem_request = fields.Boolean(
        string='Raise Per-Diem Request',
        default=False,
        help='Create a Per-Diem Request for this order before dispatching',
    )
    trip_days = fields.Integer(string='Duration (Days)', default=0)
    daily_rate = fields.Float(string='Daily Rate', digits=(10, 2))
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id,
    )

    def _create_requested_records(self):
        self.ensure_one()
        created = []
        if self.raise_fuel_request and not self.has_fuel_request:
            fuel_vals = {
                'estimated_fuel_liters': self.estimated_fuel_liters or 0.0,
                'emergency_buffer_pct': self.emergency_buffer_pct or 0.0,
                'state': 'draft',
            }
            if self.trip_id:
                fuel_vals['trip_id'] = self.trip_id.id
                if self.trip_id.request_id:
                    fuel_vals['transport_request_id'] = self.trip_id.request_id.id
            if self.mdo_id:
                fuel_vals['mdo_id'] = self.mdo_id.id
            fuel_req = self.env['fleet.fuel.request'].create(fuel_vals)
            created.append(f"Fuel Request {fuel_req.name}")
            if self.trip_id:
                self.trip_id.message_post(
                    body=_("Fuel Request %s created (pending approval before dispatch).") % fuel_req.name
                )
            elif self.mdo_id:
                self.mdo_id.message_post(
                    body=_("Fuel Request %s created (pending approval before dispatch).") % fuel_req.name
                )

        if self.raise_perdiem_request and not self.has_perdiem_request:
            perdiem_vals = {'state': 'draft'}
            if self.trip_id:
                perdiem_vals['trip_id'] = self.trip_id.id
                if self.trip_id.request_id:
                    perdiem_vals['transport_request_id'] = self.trip_id.request_id.id
            if self.mdo_id:
                perdiem_vals['mdo_id'] = self.mdo_id.id
            lines = []
            driver = False
            if self.trip_id and self.trip_id.driver_id:
                driver = self.trip_id.driver_id
            elif self.mdo_id and self.mdo_id.operator_id:
                driver = self.mdo_id.operator_id
            if driver and (self.trip_days or self.daily_rate):
                lines.append((0, 0, {
                    'employee_id': driver.id,
                    'trip_days': self.trip_days or 0,
                    'daily_rate': self.daily_rate or 0.0,
                }))
            if lines:
                perdiem_vals['line_ids'] = lines
            perdiem_req = self.env['fleet.perdiem.request'].create(perdiem_vals)
            created.append(f"Per-Diem Request {perdiem_req.name}")
            if self.trip_id:
                self.trip_id.message_post(
                    body=_("Per-Diem Request %s created (pending approval before dispatch).") % perdiem_req.name
                )
            elif self.mdo_id:
                self.mdo_id.message_post(
                    body=_("Per-Diem Request %s created (pending approval before dispatch).") % perdiem_req.name
                )
        return created

    def _do_dispatch(self):
        self.ensure_one()
        if self.trip_id:
            return self.trip_id.with_context(bypass_pre_dispatch_check=True).action_dispatch()
        if self.mdo_id:
            return self.mdo_id.with_context(bypass_pre_dispatch_check=True).action_dispatch()
        return {'type': 'ir.actions.act_window_close'}

    def action_confirm_and_dispatch(self):
        self.ensure_one()
        created = self._create_requested_records()
        if not created:
            return self._do_dispatch()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Requests Created (Approval Required)'),
                'message': _('%s created in Draft state. Please fill & approve before dispatching.') % ', '.join(created),
                'type': 'info',
                'sticky': False,
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def action_bypass_and_dispatch(self):
        self.ensure_one()
        return self._do_dispatch()

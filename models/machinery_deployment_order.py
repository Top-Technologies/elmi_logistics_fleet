from datetime import timedelta
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class MachineryDeploymentOrder(models.Model):
    _name = 'top.machinery.deployment.order'
    _description = 'Machinery, Vehicle & Equipment Deployment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='MDO Number',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
    )
    request_ids = fields.Many2many(
        'top.transport.request',
        'top_mdo_request_rel',
        'mdo_id',
        'request_id',
        string='Consolidated Machinery Requests (MR_)',
        domain="[('request_type', '=', 'machinery'), ('state', 'in', ['approved', 'assigned'])]",
        tracking=True,
    )
    request_count = fields.Integer(string='Request Count', compute='_compute_request_count')

    deployment_type = fields.Selection([
        ('machinery', 'Machinery'),
        ('vehicle', 'Vehicle (Long-Term / Personnel)'),
        ('equipment', 'Equipment'),
    ], string='Deployment Type', default='machinery', required=True, tracking=True)
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Machinery / Asset Assigned',
        required=True,
        tracking=True,
    )
    operator_id = fields.Many2one(
        'hr.employee',
        string='Primary Operator / Driver',
        tracking=True,
    )
    assistant_id = fields.Many2one(
        'hr.employee',
        string='Assistant / Greaser',
        tracking=True,
    )

    is_individual_assignment = fields.Boolean(
        string='Individual Light-Vehicle Assignment',
        default=False,
        tracking=True,
        help='Dedicated company car assignment to a manager/engineer rather than site heavy plant.',
    )
    custodian_employee_id = fields.Many2one(
        'hr.employee',
        string='Assigned Custodian (Company Car)',
        tracking=True,
    )

    project_site_id = fields.Many2one(
        'top.logistics.location',
        string='Destination Project Site / Camp',
        required=False,
        tracking=True,
    )

    date_from = fields.Datetime(
        string='Deployment Start Date',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )
    date_to = fields.Datetime(
        string='Planned Return / End Date',
        required=True,
        tracking=True,
    )
    operating_task = fields.Text(string='Scope of Work / Planned Activity')

    meter_type = fields.Selection([
        ('hours', 'Operating Hours (Heavy Plant)'),
        ('km', 'Kilometers (Light Vehicle / Truck)'),
    ], string='Meter Metric', default='hours', required=True)

    initial_meter_reading = fields.Float(string='Departure Meter Reading', tracking=True)
    return_meter_reading = fields.Float(string='Return Meter Reading', tracking=True)
    total_operated_units = fields.Float(
        string='Total Units Operated',
        compute='_compute_total_operated_units',
        store=True,
    )

    # Handover records
    handover_ids = fields.One2many(
        'fleet.vehicle.handover',
        'mdo_id',
        string='Digital Handover / Return Logs',
    )
    handover_count = fields.Integer(compute='_compute_handover_count')

    # Linked Fuel & Per-Diem Requests
    fuel_request_ids = fields.One2many(
        'fleet.fuel.request',
        'mdo_id',
        string='Fuel Requests',
    )
    perdiem_request_ids = fields.One2many(
        'fleet.perdiem.request',
        'mdo_id',
        string='Per-Diem Requests',
    )

    # Linked Incidents
    incident_ids = fields.One2many(
        'mdo.incident',
        'mdo_id',
        string='Site Incidents',
    )
    incident_count = fields.Integer(compute='_compute_incident_count')

    # Deployment Extensions
    extension_ids = fields.One2many(
        'top.mdo.extension',
        'mdo_id',
        string='Deployment Period Extensions',
    )

    state = fields.Selection([
        ('draft', 'Draft Plan'),
        ('approved', 'Approved by Fleet Manager'),
        ('dispatched', 'Dispatched to Site'),
        ('in_progress', 'Operating on Site'),
        ('completed', 'Returned and Closed'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', tracking=True)
    gantt_color = fields.Integer(string='Gantt Color', compute='_compute_gantt_color')

    fuel_rule_note = fields.Char(
        string='Fuel Supply Policy',
        readonly=True,
        default='MDO Fuel Suppressed: Fuel supplied exclusively via Site Fuel Tankers.',
    )

    @api.depends('request_ids')
    def _compute_request_count(self):
        for rec in self:
            rec.request_count = len(rec.request_ids)

    @api.depends('handover_ids')
    def _compute_handover_count(self):
        for rec in self:
            rec.handover_count = len(rec.handover_ids)

    @api.depends('incident_ids')
    def _compute_incident_count(self):
        for rec in self:
            rec.incident_count = len(rec.incident_ids)

    @api.depends('state')
    def _compute_gantt_color(self):
        color_map = {
            'draft': 0,
            'approved': 4,
            'dispatched': 2,
            'in_progress': 3,
            'completed': 10,
            'cancelled': 1,
        }
        for rec in self:
            rec.gantt_color = color_map.get(rec.state, 0)

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for rec in self:
            if rec.date_from and rec.date_to and rec.date_to < rec.date_from:
                raise ValidationError(_("Planned Return / End Date cannot be earlier than Deployment Start Date."))

    @api.constrains('initial_meter_reading', 'return_meter_reading')
    def _check_meter_readings(self):
        for rec in self:
            if rec.return_meter_reading and rec.return_meter_reading < rec.initial_meter_reading:
                raise ValidationError(_(
                    "Return Meter Reading (%.2f) cannot be lower than Departure Meter Reading (%.2f)."
                ) % (rec.return_meter_reading, rec.initial_meter_reading))

    @api.depends('initial_meter_reading', 'return_meter_reading')
    def _compute_total_operated_units(self):
        for rec in self:
            if rec.return_meter_reading >= rec.initial_meter_reading:
                rec.total_operated_units = round(rec.return_meter_reading - rec.initial_meter_reading, 1)
            else:
                rec.total_operated_units = 0.0

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('top.machinery.deployment.order') or _('New')
        return super().create(vals_list)

    def action_approve(self):
        for rec in self:
            rec.state = 'approved'
            # Mark requests as assigned
            rec.request_ids.write({'state': 'assigned'})

    def action_dispatch(self):
        if not self.env.context.get('bypass_pre_dispatch_check') and len(self) == 1:
            rec = self
            has_fuel = bool(self.env['fleet.fuel.request'].search_count([('mdo_id', '=', rec.id)]))
            has_perdiem = bool(self.env['fleet.perdiem.request'].search_count([('mdo_id', '=', rec.id)]))
            if not has_fuel or not has_perdiem:
                return {
                    'name': _('Pre-Dispatch Fuel & Per-Diem Check'),
                    'type': 'ir.actions.act_window',
                    'res_model': 'fleet.pre.dispatch.wizard',
                    'view_mode': 'form',
                    'target': 'new',
                    'context': {
                        'default_mdo_id': rec.id,
                        'default_has_fuel_request': has_fuel,
                        'default_has_perdiem_request': has_perdiem,
                    },
                }
            unapproved_fuel = rec.fuel_request_ids.filtered(lambda r: r.state in ('draft', 'submitted'))
            unapproved_perdiem = rec.perdiem_request_ids.filtered(lambda r: r.state in ('draft', 'submitted'))
            if unapproved_fuel or unapproved_perdiem:
                raise UserError(_(
                    "Cannot dispatch yet: linked Fuel Request(s) and/or Per-Diem Request(s) must be approved first."
                ))
        for rec in self:
            rec.state = 'dispatched'
            rec.vehicle_id.write({'operational_status': 'on_trip'})
            rec.request_ids.write({'state': 'dispatched'})

    def action_start_operations(self):
        for rec in self:
            if rec.state != 'dispatched':
                raise UserError(_("Only dispatched deployment orders can start site operations."))
            rec.state = 'in_progress'
            rec.request_ids.write({'state': 'in_transit'})

    def action_return_close(self):
        for rec in self:
            if not rec.return_meter_reading or rec.return_meter_reading <= 0:
                raise UserError(_("Return Meter Reading must be filled before returning and closing the MDO."))
            if rec.return_meter_reading < rec.initial_meter_reading:
                raise UserError(_(
                    "Return Meter Reading (%.2f) cannot be lower than Departure Meter Reading (%.2f)."
                ) % (rec.return_meter_reading, rec.initial_meter_reading))
            rec.state = 'completed'
            rec.vehicle_id.write({'operational_status': 'available'})
            rec.request_ids.write({'state': 'completed'})

    def action_cancel(self):
        for rec in self:
            if rec.state in ('dispatched', 'in_progress', 'completed'):
                raise UserError(_("Cannot cancel an active or completed deployment order."))
            rec.state = 'cancelled'
            if rec.request_ids:
                rec.request_ids.write({'state': 'approved'})

    def action_reset_to_draft(self):
        for rec in self:
            if rec.state not in ('completed', 'cancelled'):
                raise UserError(_("Only completed or cancelled deployment orders can be reset to draft."))
            rec.state = 'draft'
            rec.vehicle_id.write({'operational_status': 'available'})
            if rec.request_ids:
                rec.request_ids.write({'state': 'approved'})

    def action_report_incident(self):
        self.ensure_one()
        return {
            'name': _('Report MDO Incident'),
            'type': 'ir.actions.act_window',
            'res_model': 'mdo.incident',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_mdo_id': self.id,
                'default_vehicle_id': self.vehicle_id.id if self.vehicle_id else False,
                'default_operator_id': self.operator_id.id if self.operator_id else False,
            },
        }


class MdoExtension(models.Model):
    _name = 'top.mdo.extension'
    _description = 'MDO Deployment Extension Log'
    _inherit = ['mail.thread']

    mdo_id = fields.Many2one(
        'top.machinery.deployment.order',
        string='Deployment Order',
        required=True,
        ondelete='cascade',
    )
    request_id = fields.Many2one(
        'top.transport.request',
        string='Extension Request',
        help='Requisition requesting the extension.',
    )
    previous_return_date = fields.Datetime(string='Previous End Date', required=True)
    extended_return_date = fields.Datetime(string='Extended End Date', required=True)
    reason = fields.Text(string='Reason for Extension', required=True)
    approved_by_id = fields.Many2one('res.users', string='Approved By', default=lambda self: self.env.user)
    date_approved = fields.Datetime(default=fields.Datetime.now)

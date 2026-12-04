# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class FleetFuelRequest(models.Model):
    _name = 'fleet.fuel.request'
    _description = 'Fleet Fuel Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    
    name = fields.Char(
        string='Request No',
        required=True,
        default='New',
        copy=False,
        readonly=True,
        tracking=True
    )
    date = fields.Date(
        string='Request Date',
        required=True,
        default=fields.Date.context_today,
        tracking=True
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company
    )
    
    # Source
    transport_request_id = fields.Many2one(
        'top.transport.request',
        string='Transport Request',
        ondelete='cascade'
    )
    two_id = fields.Many2one(
        'top.transport.work.order',
        string='Consolidated Request',
        ondelete='cascade'
    )
    trip_id = fields.Many2one(
        'top.fleet.trip',
        string='Fleet Trip (TWO)',
        ondelete='cascade'
    )
    mdo_id = fields.Many2one(
        'top.machinery.deployment.order',
        string='Machinery Deployment Order',
        ondelete='cascade'
    )
    
    # Fuel details
    estimated_fuel_liters = fields.Float(
        string='Estimated Fuel (Liters)',
        required=True
    )
    emergency_buffer_pct = fields.Float(
        string='Emergency Buffer %',
        default=5.0
    )
    total_fuel_liters = fields.Float(
        string='Total Fuel with Buffer (Liters)',
        compute='_compute_total',
        store=True
    )
    
    # Approval
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
        ('issued', 'Issued'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True)
    
    approved_by = fields.Many2one(
        'res.users',
        string='Approved By',
        readonly=True,
        tracking=True
    )
    approved_date = fields.Datetime(
        string='Approved Date',
        readonly=True
    )
    
    # Issuance
    issued_by = fields.Many2one(
        'res.users',
        string='Issued By',
        readonly=True,
        tracking=True
    )
    issued_date = fields.Datetime(
        string='Issued Date',
        readonly=True
    )
    actual_fuel_liters = fields.Float(
        string='Actual Fuel Issued (Liters)'
    )
    
    # Variance tracking
    fuel_variance_liters = fields.Float(
        string='Variance (Liters)',
        compute='_compute_variance',
        store=True
    )
    fuel_variance_pct = fields.Float(
        string='Variance %',
        compute='_compute_variance',
        store=True
    )
    
    notes = fields.Text(string='Notes')
    
    @api.depends('estimated_fuel_liters', 'emergency_buffer_pct')
    def _compute_total(self):
        for request in self:
            buffer = request.estimated_fuel_liters * (request.emergency_buffer_pct / 100.0)
            request.total_fuel_liters = request.estimated_fuel_liters + buffer
    
    @api.depends('total_fuel_liters', 'actual_fuel_liters')
    def _compute_variance(self):
        for request in self:
            if request.actual_fuel_liters > 0:
                request.fuel_variance_liters = request.actual_fuel_liters - request.total_fuel_liters
                if request.total_fuel_liters > 0:
                    request.fuel_variance_pct = (request.fuel_variance_liters / request.total_fuel_liters) * 100
                else:
                    request.fuel_variance_pct = 0.0
            else:
                request.fuel_variance_liters = 0.0
                request.fuel_variance_pct = 0.0
    
    @api.onchange('trip_id')
    def _onchange_trip_id_set_tr(self):
        if self.trip_id and not self.transport_request_id:
            tr = self.trip_id.request_id or self.trip_id.request_ids[:1]
            if tr:
                self.transport_request_id = tr

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('trip_id') and not vals.get('transport_request_id'):
                trip = self.env['top.fleet.trip'].browse(vals['trip_id'])
                tr = trip.request_id or trip.request_ids[:1]
                if tr:
                    vals['transport_request_id'] = tr.id
            if vals.get('name', 'New') == 'New':
                date_str = fields.Date.today().strftime('%y%m%d')
                sequence = self.env['ir.sequence'].next_by_code('fleet.fuel.request') or '001'
                vals['name'] = f'FR_{date_str}_{sequence}'
        return super().create(vals_list)
    
    def action_submit(self):
        """Submit fuel request for approval"""
        for request in self:
            if request.state != 'draft':
                raise ValidationError(_('Only draft requests can be submitted.'))
            if request.total_fuel_liters <= 0:
                raise ValidationError(_('Total fuel must be greater than zero.'))
            
            request.write({'state': 'submitted'})
            
            # Create activity for fleet manager
            request.activity_schedule(
                'mail.mail_activity_data_todo',
                summary=f'Approve fuel request {request.name}',
                note=f'Fuel requested: {request.total_fuel_liters:.1f}L',
            )
        
        return True
    
    def action_approve(self):
        """Approve fuel request"""
        for request in self:
            if request.state != 'submitted':
                raise ValidationError(_('Only submitted requests can be approved.'))
            
            request.write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
            
            # Update TWO/MDO state
            if request.two_id:
                request.two_id.write({'state': 'ready'})
        
        return True
    
    def action_issue(self):
        """Issue fuel"""
        for request in self:
            if request.state != 'approved':
                raise ValidationError(_('Only approved requests can be issued.'))
            
            if not request.actual_fuel_liters:
                request.actual_fuel_liters = request.total_fuel_liters
            
            request.write({
                'state': 'issued',
                'issued_by': self.env.user.id,
                'issued_date': fields.Datetime.now(),
            })
        
        return True
    
    def action_cancel(self):
        """Cancel fuel request"""
        for request in self:
            if request.state == 'issued':
                raise ValidationError(_('Cannot cancel issued fuel requests.'))
            request.write({'state': 'cancelled'})
        return True

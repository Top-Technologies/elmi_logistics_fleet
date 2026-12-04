# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class FleetPerdiemRequest(models.Model):
    _name = 'fleet.perdiem.request'
    _description = 'Fleet Per-Diem Request'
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
        string='Transport Request',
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
    
    # Per-diem lines
    line_ids = fields.One2many(
        'fleet.perdiem.request.line',
        'request_id',
        string='Per-Diem Lines'
    )
    
    # Totals
    total_amount = fields.Monetary(
        string='Total Amount',
        compute='_compute_total',
        store=True,
        currency_field='currency_id'
    )
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id
    )
    
    # Approval
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('approved', 'Approved'),
        ('paid', 'Paid'),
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
    
    paid_by = fields.Many2one(
        'res.users',
        string='Paid By',
        readonly=True,
        tracking=True
    )
    paid_date = fields.Datetime(
        string='Paid Date',
        readonly=True
    )
    
    notes = fields.Text(string='Notes')
    
    @api.depends('line_ids.total_amount')
    def _compute_total(self):
        for request in self:
            request.total_amount = sum(request.line_ids.mapped('total_amount'))
    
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
                sequence = self.env['ir.sequence'].next_by_code('fleet.perdiem.request') or '001'
                vals['name'] = f'PD_{date_str}_{sequence}'
        return super().create(vals_list)
    
    def action_submit(self):
        """Submit per-diem request for approval"""
        for request in self:
            if request.state != 'draft':
                raise ValidationError(_('Only draft requests can be submitted.'))
            if not request.line_ids:
                raise ValidationError(_('Please add at least one per-diem line.'))
            
            request.write({'state': 'submitted'})
            
            # Create activity for fleet manager
            request.activity_schedule(
                'mail.mail_activity_data_todo',
                summary=f'Approve per-diem request {request.name}',
                note=f'Total amount: {request.currency_id.symbol}{request.total_amount:.2f}',
            )
        
        return True
    
    def action_approve(self):
        """Approve per-diem request"""
        for request in self:
            if request.state != 'submitted':
                raise ValidationError(_('Only submitted requests can be approved.'))
            
            request.write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approved_date': fields.Datetime.now(),
            })
        
        return True
    
    def action_mark_paid(self):
        """Mark as paid"""
        for request in self:
            if request.state != 'approved':
                raise ValidationError(_('Only approved requests can be marked as paid.'))
            
            request.write({
                'state': 'paid',
                'paid_by': self.env.user.id,
                'paid_date': fields.Datetime.now(),
            })
        
        return True
    
    def action_cancel(self):
        """Cancel per-diem request"""
        for request in self:
            if request.state == 'paid':
                raise ValidationError(_('Cannot cancel paid per-diem requests.'))
            request.write({'state': 'cancelled'})
        return True


class FleetPerdiemRequestLine(models.Model):
    _name = 'fleet.perdiem.request.line'
    _description = 'Fleet Per-Diem Request Line'
    _order = 'request_id, sequence, id'
    
    request_id = fields.Many2one(
        'fleet.perdiem.request',
        required=True,
        ondelete='cascade'
    )
    sequence = fields.Integer(string='Sequence', default=10)
    
    employee_id = fields.Many2one(
        'hr.employee',
        string='Driver/Operator',
        required=True
    )
    employee_name = fields.Char(
        related='employee_id.name',
        string='Name',
        store=True
    )
    employee_job = fields.Char(
        related='employee_id.job_title',
        string='Position',
        store=True
    )
    
    # Trip details
    trip_days = fields.Integer(
        string='Number of Days',
        default=1,
        required=True
    )
    daily_rate = fields.Monetary(
        string='Daily Rate',
        currency_field='currency_id',
        required=True
    )
    
    # Calculations
    total_amount = fields.Monetary(
        string='Total Amount',
        compute='_compute_total',
        store=True,
        currency_field='currency_id'
    )
    currency_id = fields.Many2one(
        related='request_id.currency_id'
    )
    
    notes = fields.Char(string='Notes')
    
    @api.depends('trip_days', 'daily_rate')
    def _compute_total(self):
        for line in self:
            line.total_amount = line.trip_days * line.daily_rate
    
    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        """Set default daily rate based on employee/position"""
        if self.employee_id:
            # TODO: Get rate from HR config based on position
            self.daily_rate = 500.0  # Default rate

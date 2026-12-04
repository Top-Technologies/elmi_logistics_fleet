# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError
from datetime import timedelta


class TransportWorkOrder(models.Model):
    _name = 'top.transport.work.order'
    _description = 'Transport Request - Multi-Request Consolidation'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    
    name = fields.Char(
        string='TWO Number',
        required=True,
        default='New',
        copy=False,
        readonly=True,
        tracking=True
    )
    date = fields.Date(
        string='Order Date',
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
    
    # Consolidated Requests (KEY FEATURE - Requirement 3)
    request_ids = fields.Many2many(
        'top.transport.request',
        'two_request_rel',
        'two_id',
        'request_id',
        string='Consolidated Transport Requests',
        domain=[('state', '=', 'approved'), ('two_id', '=', False)],
        help='Multiple approved requests consolidated into this work order'
    )
    request_count = fields.Integer(
        string='Number of Requests',
        compute='_compute_request_count',
        store=True
    )
    
    # Waypoints with source tracking (Requirement 2)
    waypoint_ids = fields.One2many(
        'top.fleet.trip.waypoint',
        'two_id',
        string='Stops/Waypoints'
    )
    waypoint_count = fields.Integer(
        string='Number of Stops',
        compute='_compute_waypoint_count',
        store=True
    )
    
    # Vehicles and Drivers
    vehicle_ids = fields.Many2many(
        'fleet.vehicle',
        'two_vehicle_rel',
        string='Assigned Vehicles'
    )
    driver_ids = fields.Many2many(
        'hr.employee',
        'two_driver_rel',
        string='Assigned Drivers',
        domain=[('is_driver', '=', True)]
    )
    
    # Calculations
    total_est_km = fields.Float(
        string='Total Est. Distance (KM)',
        compute='_compute_totals',
        store=True
    )
    total_actual_km = fields.Float(
        string='Total Actual Distance (KM)'
    )
    
    # Fuel estimation
    estimated_fuel_liters = fields.Float(
        string='Estimated Fuel (Liters)',
        compute='_compute_fuel_estimate',
        store=True
    )
    emergency_fuel_pct = fields.Float(
        string='Emergency Fuel Buffer (%)',
        default=5.0,
        help='Additional fuel percentage for emergencies'
    )
    total_fuel_liters = fields.Float(
        string='Total Fuel with Buffer (Liters)',
        compute='_compute_fuel_estimate',
        store=True
    )
    
    # Pre-Dispatch Requests (Requirement 4)
    fuel_request_id = fields.Many2one(
        'fleet.fuel.request',
        string='Fuel Request',
        readonly=True
    )
    fuel_request_generated = fields.Boolean(
        string='Fuel Request Generated',
        default=False
    )
    perdiem_request_id = fields.Many2one(
        'fleet.perdiem.request',
        string='Per-Diem Request',
        readonly=True
    )
    perdiem_request_generated = fields.Boolean(
        string='Per-Diem Request Generated',
        default=False
    )
    
    # State
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('fuel_pending', 'Awaiting Fuel'),
        ('ready', 'Ready for Dispatch'),
        ('dispatched', 'Dispatched'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True)
    
    # Scheduling (Requirement 8)
    estimated_start_date = fields.Datetime(
        string='Estimated Start',
        default=fields.Datetime.now,
        tracking=True
    )
    estimated_completion_date = fields.Datetime(
        string='Estimated Completion',
        compute='_compute_estimated_completion',
        store=True
    )
    actual_start_date = fields.Datetime(
        string='Actual Start',
        readonly=True
    )
    actual_completion_date = fields.Datetime(
        string='Actual Completion',
        readonly=True
    )
    
    # Priority
    priority = fields.Selection([
        ('normal', 'Normal'),
        ('high', 'High'),
        ('urgent', 'Urgent'),
    ], default='normal', string='Priority', tracking=True)
    
    # Notes
    notes = fields.Text(string='Notes')
    
    @api.depends('request_ids')
    def _compute_request_count(self):
        for two in self:
            two.request_count = len(two.request_ids)
    
    @api.depends('waypoint_ids')
    def _compute_waypoint_count(self):
        for two in self:
            two.waypoint_count = len(two.waypoint_ids)
    
    @api.depends('request_ids.estimated_distance')
    def _compute_totals(self):
        for two in self:
            # Sum distances from transport requests
            two.total_est_km = sum(two.request_ids.mapped('estimated_distance') or [0])
    
    @api.depends('total_est_km', 'vehicle_ids', 'emergency_fuel_pct')
    def _compute_fuel_estimate(self):
        for two in self:
            if two.vehicle_ids and two.total_est_km > 0:
                # Average fuel consumption from vehicles (L/100km)
                avg_consumption = sum(two.vehicle_ids.mapped('fuel_consumption_rate')) / len(two.vehicle_ids) if two.vehicle_ids else 15.0
                estimated = (two.total_est_km / 100.0) * avg_consumption
                buffer = estimated * (two.emergency_fuel_pct / 100.0)
                two.estimated_fuel_liters = estimated
                two.total_fuel_liters = estimated + buffer
            else:
                two.estimated_fuel_liters = 0.0
                two.total_fuel_liters = 0.0
    
    @api.depends('estimated_start_date', 'total_est_km')
    def _compute_estimated_completion(self):
        for two in self:
            if two.estimated_start_date:
                # Estimate 50 km/hour average speed, minimum 8 hours so Gantt always has a valid stop date
                hours = (two.total_est_km / 50.0) if two.total_est_km > 0 else 8.0
                hours = max(hours, 4.0)
                two.estimated_completion_date = two.estimated_start_date + timedelta(hours=hours)
            else:
                two.estimated_completion_date = False
    
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                date_str = fields.Date.today().strftime('%y%m%d')
                sequence = self.env['ir.sequence'].next_by_code('top.transport.work.order') or '001'
                vals['name'] = f'TR_{date_str}_{sequence}'
        return super().create(vals_list)
    
    def action_confirm(self):
        """Confirm TWO and generate fuel + per-diem requests"""
        for two in self:
            if not two.request_ids:
                raise ValidationError(_('Cannot confirm TWO without consolidated requests.'))
            if not two.vehicle_ids:
                raise ValidationError(_('Please assign at least one vehicle before confirming.'))
            if not two.driver_ids:
                raise ValidationError(_('Please assign at least one driver before confirming.'))
            
            two.write({'state': 'confirmed'})
            
            # Generate fuel request (Requirement 4)
            if not two.fuel_request_id:
                two._generate_fuel_request()
            
            # Generate per-diem request (Requirement 4)
            if not two.perdiem_request_id:
                two._generate_perdiem_request()
        
        return True
    
    def _generate_fuel_request(self):
        """Auto-generate fuel request based on estimated consumption"""
        self.ensure_one()
        
        fuel_request = self.env['fleet.fuel.request'].create({
            'two_id': self.id,
            'estimated_fuel_liters': self.estimated_fuel_liters,
            'emergency_buffer_pct': self.emergency_fuel_pct,
            'notes': f'Auto-generated for TWO {self.name} with {self.request_count} requests',
        })
        
        self.write({
            'fuel_request_id': fuel_request.id,
            'fuel_request_generated': True,
            'state': 'fuel_pending',
        })
        
        # Create activity for fuel officer
        self.activity_schedule(
            'mail.mail_activity_data_todo',
            summary=f'Approve fuel request for {self.name}',
            note=f'Fuel needed: {self.total_fuel_liters:.1f}L',
            user_id=self.env.ref('elmi_logistics_fleet.group_fuel_logistics_officer').users[0].id if self.env.ref('elmi_logistics_fleet.group_fuel_logistics_officer', False) else self.env.user.id,
        )
        
        return fuel_request
    
    def _generate_perdiem_request(self):
        """Auto-generate per-diem request for drivers"""
        self.ensure_one()
        
        if not self.driver_ids:
            return
        
        # Estimate trip duration (1 day per 500 km)
        trip_days = max(1, int(self.total_est_km / 500))
        daily_rate = 500.0  # Default, should come from HR config
        
        perdiem_request = self.env['fleet.perdiem.request'].create({
            'two_id': self.id,
            'notes': f'Auto-generated for TWO {self.name}',
            'line_ids': [(0, 0, {
                'employee_id': driver.id,
                'trip_days': trip_days,
                'daily_rate': daily_rate,
            }) for driver in self.driver_ids]
        })
        
        self.write({
            'perdiem_request_id': perdiem_request.id,
            'perdiem_request_generated': True,
        })
        
        return perdiem_request
    
    def action_dispatch(self):
        """Dispatch the TWO"""
        for two in self:
            if two.state not in ('ready', 'confirmed'):
                raise ValidationError(_('TWO must be in Ready or Confirmed state to dispatch.'))
            
            two.write({
                'state': 'dispatched',
                'actual_start_date': fields.Datetime.now(),
            })
            
            # Update consolidated requests
            two.request_ids.write({'state': 'dispatched'})
        
        return True
    
    def action_complete(self):
        """Complete the TWO"""
        for two in self:
            # Validate all waypoints completed (optional)
            # incomplete = two.waypoint_ids.filtered(lambda w: w.state != 'completed')
            # if incomplete:
            #     raise ValidationError(_('All waypoints must be completed before closing the TWO.'))
            
            two.write({
                'state': 'completed',
                'actual_completion_date': fields.Datetime.now(),
            })
            
            # Update consolidated requests
            two.request_ids.write({'state': 'completed'})
        
        return True
    
    def action_cancel(self):
        """Cancel the TWO"""
        for two in self:
            two.write({'state': 'cancelled'})
            # Note: Don't auto-cancel requests as they might be re-consolidated
        return True
    
    def action_view_requests(self):
        """View consolidated requests"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Consolidated Requests',
            'res_model': 'top.transport.request',
            'domain': [('id', 'in', self.request_ids.ids)],
            'view_mode': 'tree,form',
            'target': 'current',
        }

    def action_view_waypoints(self):
        """View waypoints for this transport request"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Waypoints',
            'res_model': 'top.fleet.trip.waypoint',
            'domain': [('id', 'in', self.waypoint_ids.ids)],
            'view_mode': 'list,form',
            'target': 'current',
        }
    
    def action_view_fuel_request(self):
        """View fuel request"""
        self.ensure_one()
        if not self.fuel_request_id:
            raise UserError(_('No fuel request generated yet.'))
        return {
            'type': 'ir.actions.act_window',
            'name': 'Fuel Request',
            'res_model': 'fleet.fuel.request',
            'res_id': self.fuel_request_id.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def action_view_perdiem_request(self):
        """View per-diem request"""
        self.ensure_one()
        if not self.perdiem_request_id:
            raise UserError(_('No per-diem request generated yet.'))
        return {
            'type': 'ir.actions.act_window',
            'name': 'Per-Diem Request',
            'res_model': 'fleet.perdiem.request',
            'res_id': self.perdiem_request_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class RequestConsolidationWizard(models.TransientModel):
    _name = 'request.consolidation.wizard'
    _description = 'Transport Request Consolidation Wizard'

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        active_ids = self.env.context.get('active_ids', [])
        if active_ids and self.env.context.get('active_model') == 'top.transport.request':
            requests = self.env['top.transport.request'].browse(active_ids).filtered(
                lambda r: r.state == 'approved' and not r.two_id and not r.mdo_id
            )
            if requests:
                res['request_ids'] = [(6, 0, requests.ids)]
        return res
    
    consolidation_type = fields.Selection([
        ('two', 'Transport Work Order (TWO)'),
        ('mdo', 'Machinery Deployment Order (MDO)'),
    ], string='Consolidation Type', required=True, default='two')
    
    request_ids = fields.Many2many(
        'top.transport.request',
        'consolidation_wizard_request_rel',
        string='Requests to Consolidate',
        domain=[('state', '=', 'approved'), ('two_id', '=', False), ('mdo_id', '=', False)]
    )
    
    date = fields.Date(
        string='Order Date',
        required=True,
        default=fields.Date.context_today
    )
    
    # Preview calculations
    total_requests = fields.Integer(
        string='Total Requests',
        compute='_compute_preview',
        store=True
    )
    request_types = fields.Char(
        string='Request Types',
        compute='_compute_preview',
        store=True
    )
    pickup_locations = fields.Text(
        string='Pickup Locations',
        compute='_compute_preview',
        store=True
    )
    delivery_locations = fields.Text(
        string='Delivery Locations',
        compute='_compute_preview',
        store=True
    )
    estimated_stops = fields.Integer(
        string='Estimated Stops',
        compute='_compute_preview',
        store=True
    )
    
    # Optional pre-assignment
    vehicle_ids = fields.Many2many(
        'fleet.vehicle',
        'consolidation_wizard_vehicle_rel',
        string='Assign Vehicles (Optional)'
    )
    driver_ids = fields.Many2many(
        'hr.employee',
        'consolidation_wizard_driver_rel',
        string='Assign Drivers (Optional)',
        domain=[('is_driver', '=', True)]
    )
    
    @api.depends('request_ids')
    def _compute_preview(self):
        for wizard in self:
            wizard.total_requests = len(wizard.request_ids)
            
            # Request types
            types = set(wizard.request_ids.mapped('request_type'))
            wizard.request_types = ', '.join([t.upper().replace('_', ' ') for t in types])
            
            # Pickup locations
            pickups = []
            for req in wizard.request_ids:
                if req.pickup_location_id:
                    pickups.append(req.pickup_location_id.name)
                elif req.origin_description:
                    pickups.append(req.origin_description)
            wizard.pickup_locations = '\n'.join(set([p for p in pickups if p])) or 'N/A'
            
            # Delivery locations
            deliveries = []
            for req in wizard.request_ids:
                if req.delivery_location_id:
                    deliveries.append(req.delivery_location_id.name)
                elif req.destination_description:
                    deliveries.append(req.destination_description)
            wizard.delivery_locations = '\n'.join(set([d for d in deliveries if d])) or 'N/A'
            
            # Estimated stops (pickup + delivery for each request)
            wizard.estimated_stops = len(wizard.request_ids) * 2
    
    def action_consolidate(self):
        """Create TWO or MDO from selected requests"""
        if not self.request_ids:
            raise ValidationError(_('Please select at least one request to consolidate.'))
        
        if self.consolidation_type == 'two':
            return self._create_two()
        else:
            return self._create_mdo()
    
    def _create_two(self):
        """Create Transport Request from selected requests"""
        # Create TWO
        two_vals = {
            'date': self.date,
            'request_ids': [(6, 0, self.request_ids.ids)],
        }
        
        if self.vehicle_ids:
            two_vals['vehicle_ids'] = [(6, 0, self.vehicle_ids.ids)]
        if self.driver_ids:
            two_vals['driver_ids'] = [(6, 0, self.driver_ids.ids)]
        
        two = self.env['top.transport.work.order'].create(two_vals)
        
        # Create waypoints from all requests with source tracking (Requirement 2)
        self._create_waypoints(two)
        
        # Update requests
        self.request_ids.write({'two_id': two.id})
        
        # Send notification
        two.message_post(
            body=_('TWO created by consolidating %d requests: %s') % (
                len(self.request_ids),
                ', '.join(self.request_ids.mapped('name'))
            )
        )
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'Transport Work Order',
            'res_model': 'top.transport.work.order',
            'res_id': two.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def _create_mdo(self):
        """Create Machinery Deployment Order from selected requests"""
        # Filter only machinery requests
        machinery_requests = self.request_ids.filtered(lambda r: r.request_type == 'machinery')
        if not machinery_requests:
            raise ValidationError(_('No machinery requests selected for MDO consolidation.'))
        
        # Note: MDO creation logic depends on existing MDO model structure
        # This is a simplified version
        mdo = self.env['top.machinery.deployment.order'].create({
            'date': self.date,
            'request_ids': [(6, 0, machinery_requests.ids)],
        })
        
        # Update requests
        machinery_requests.write({'mdo_id': mdo.id})
        
        # Send notification
        mdo.message_post(
            body=_('MDO created by consolidating %d machinery requests: %s') % (
                len(machinery_requests),
                ', '.join(machinery_requests.mapped('name'))
            )
        )
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'Machinery Deployment Order',
            'res_model': 'top.machinery.deployment.order',
            'res_id': mdo.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def _create_waypoints(self, two):
        """Create waypoints with source request tracking (Requirement 2)"""
        sequence = 10
        Waypoint = self.env['top.fleet.trip.waypoint']
        
        for request in self.request_ids:
            # Pickup waypoint
            if request.pickup_location_id or request.origin_description:
                Waypoint.create({
                    'two_id': two.id,
                    'location_id': request.pickup_location_id.id if request.pickup_location_id else False,
                    'location_name': request.pickup_location_id.name if request.pickup_location_id else request.origin_description or 'Pickup',
                    'stop_type': 'pickup',
                    'source_request_id': request.id,  # KEY: Track source request
                    'request_id': request.id,
                    'sequence': sequence,
                    'cargo_or_passenger_notes': f'From request {request.name}',
                })
                sequence += 10
            
            # Delivery waypoint
            if request.delivery_location_id or request.destination_description:
                Waypoint.create({
                    'two_id': two.id,
                    'location_id': request.delivery_location_id.id if request.delivery_location_id else False,
                    'location_name': request.delivery_location_id.name if request.delivery_location_id else request.destination_description or 'Delivery',
                    'stop_type': 'delivery',
                    'source_request_id': request.id,  # KEY: Track source request
                    'request_id': request.id,
                    'sequence': sequence,
                    'cargo_or_passenger_notes': f'From request {request.name}',
                })
                sequence += 10

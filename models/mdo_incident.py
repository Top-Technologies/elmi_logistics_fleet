# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class MdoIncident(models.Model):
    _name = 'mdo.incident'
    _description = 'Machinery Deployment Incident Report'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'incident_date desc, id desc'
    
    name = fields.Char(
        string='Incident No',
        required=True,
        default='New',
        copy=False,
        readonly=True,
        tracking=True
    )
    incident_date = fields.Datetime(
        string='Incident Date & Time',
        required=True,
        default=fields.Datetime.now,
        tracking=True
    )
    reported_date = fields.Datetime(
        string='Reported Date',
        default=fields.Datetime.now,
        readonly=True
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company
    )
    
    # Relations
    mdo_id = fields.Many2one(
        'top.machinery.deployment.order',
        string='MDO',
        required=True,
        ondelete='restrict'
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Machine/Vehicle',
        required=True,
    )
    operator_id = fields.Many2one(
        'hr.employee',
        string='Operator',
        required=True,
    )
    
    # Location
    location_id = fields.Many2one(
        'top.logistics.location',
        string='Incident Location'
    )
    location_description = fields.Text(
        string='Location Description',
        required=True
    )
    
    # Incident details
    incident_type = fields.Selection([
        ('breakdown', 'Mechanical Breakdown'),
        ('accident', 'Accident'),
        ('damage', 'Damage'),
        ('theft', 'Theft/Vandalism'),
        ('fire', 'Fire'),
        ('collision', 'Collision'),
        ('rollover', 'Rollover'),
        ('other', 'Other'),
    ], string='Incident Type', required=True, tracking=True)
    
    severity = fields.Selection([
        ('minor', 'Minor'),
        ('moderate', 'Moderate'),
        ('major', 'Major'),
        ('critical', 'Critical'),
    ], string='Severity', required=True, default='moderate', tracking=True)
    
    description = fields.Text(
        string='Incident Description',
        required=True
    )
    cause = fields.Text(string='Probable Cause')
    
    # Damage assessment
    machine_damage = fields.Text(string='Machine Damage Description')
    property_damage = fields.Text(string='Property Damage Description')
    third_party_damage = fields.Text(string='Third Party Damage')
    
    injury_occurred = fields.Boolean(
        string='Personal Injury Occurred',
        tracking=True
    )
    injury_description = fields.Text(string='Injury Description')
    injury_count = fields.Integer(string='Number of Injured')
    
    fatality_occurred = fields.Boolean(
        string='Fatality Occurred',
        tracking=True
    )
    fatality_count = fields.Integer(string='Number of Fatalities')
    
    # Costs
    estimated_repair_cost = fields.Monetary(
        string='Estimated Repair Cost',
        currency_field='currency_id'
    )
    actual_repair_cost = fields.Monetary(
        string='Actual Repair Cost',
        currency_field='currency_id'
    )
    downtime_days = fields.Integer(string='Downtime (Days)')
    downtime_cost = fields.Monetary(
        string='Downtime Cost',
        compute='_compute_downtime_cost',
        store=True,
        currency_field='currency_id'
    )
    total_cost = fields.Monetary(
        string='Total Cost',
        compute='_compute_total_cost',
        store=True,
        currency_field='currency_id'
    )
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id
    )
    
    # Insurance claim (Requirement 6)
    insurance_claim_required = fields.Boolean(
        string='Insurance Claim Required',
        tracking=True
    )
    insurance_claim_id = fields.Many2one(
        'fleet.insurance.claim',
        string='Insurance Claim'
    )
    insurance_claim_amount = fields.Monetary(
        string='Claim Amount',
        currency_field='currency_id'
    )
    insurance_claim_status = fields.Selection(
        related='insurance_claim_id.state',
        string='Claim Status',
        store=True
    )
    
    # Investigation
    investigation_required = fields.Boolean(
        string='Investigation Required',
        default=True,
        tracking=True
    )
    investigated_by = fields.Many2one(
        'res.users',
        string='Investigated By'
    )
    investigation_date = fields.Date(string='Investigation Date')
    investigation_findings = fields.Text(string='Investigation Findings')
    root_cause_analysis = fields.Text(string='Root Cause Analysis')
    preventive_actions = fields.Text(string='Preventive Actions')
    
    # Maintenance integration (Requirement 7)
    maintenance_request_id = fields.Many2one(
        'maintenance.request',
        string='Maintenance Request',
        readonly=True
    )
    maintenance_request_created = fields.Boolean(
        string='Maintenance Request Created',
        compute='_compute_maintenance_created',
        store=True
    )
    maintenance_status = fields.Char(
        related='maintenance_request_id.stage_id.name',
        string='Maintenance Status',
        readonly=True
    )
    
    # State
    state = fields.Selection([
        ('draft', 'Draft'),
        ('reported', 'Reported'),
        ('under_investigation', 'Under Investigation'),
        ('maintenance_pending', 'Maintenance Pending'),
        ('under_repair', 'Under Repair'),
        ('resolved', 'Resolved'),
        ('closed', 'Closed'),
    ], default='draft', required=True, tracking=True)
    
    # Attachments
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'mdo_incident_attachment_rel',
        'incident_id',
        'attachment_id',
        string='Photos/Documents'
    )
    attachment_count = fields.Integer(
        string='Attachments',
        compute='_compute_attachment_count'
    )
    
    # Witnesses
    witness_ids = fields.Many2many(
        'hr.employee',
        'mdo_incident_witness_rel',
        string='Witnesses'
    )
    
    @api.depends('maintenance_request_id')
    def _compute_maintenance_created(self):
        for incident in self:
            incident.maintenance_request_created = bool(incident.maintenance_request_id)
    
    @api.depends('downtime_days')
    def _compute_downtime_cost(self):
        for incident in self:
            # Simplified - set downtime cost manually or add daily_rental_rate to fleet.vehicle later
            incident.downtime_cost = 0.0
    
    @api.depends('actual_repair_cost', 'downtime_cost')
    def _compute_total_cost(self):
        for incident in self:
            incident.total_cost = incident.actual_repair_cost + incident.downtime_cost
    
    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for incident in self:
            incident.attachment_count = len(incident.attachment_ids)
    
    @api.onchange('mdo_id')
    def _onchange_mdo_id(self):
        if self.mdo_id:
            if self.mdo_id.vehicle_id:
                self.vehicle_id = self.mdo_id.vehicle_id
            op = self.mdo_id.operator_id or self.mdo_id.custodian_employee_id
            if op:
                self.operator_id = op
            if self.mdo_id.project_site_id:
                self.location_id = self.mdo_id.project_site_id
                if not self.location_description:
                    self.location_description = self.mdo_id.project_site_id.name

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('mdo_id'):
                mdo = self.env['top.machinery.deployment.order'].browse(vals['mdo_id'])
                if mdo.exists():
                    if not vals.get('vehicle_id') and mdo.vehicle_id:
                        vals['vehicle_id'] = mdo.vehicle_id.id
                    if not vals.get('operator_id'):
                        op = mdo.operator_id or mdo.custodian_employee_id
                        if op:
                            vals['operator_id'] = op.id
                    if not vals.get('location_id') and mdo.project_site_id:
                        vals['location_id'] = mdo.project_site_id.id
                    if not vals.get('location_description') and mdo.project_site_id:
                        vals['location_description'] = mdo.project_site_id.name
            if vals.get('name', 'New') == 'New':
                date_str = fields.Date.today().strftime('%y%m%d')
                sequence = self.env['ir.sequence'].next_by_code('mdo.incident') or '001'
                vals['name'] = f'MDO_INC_{date_str}_{sequence}'
        return super().create(vals_list)
    
    def action_report(self):
        """Submit incident report"""
        for incident in self:
            if incident.state != 'draft':
                raise ValidationError(_('Only draft incidents can be reported.'))
            
            incident.write({
                'state': 'reported',
                'reported_date': fields.Datetime.now(),
            })
            
            # Notify fleet manager
            incident.message_post(
                body=_('Incident report submitted for investigation.'),
                subject=f'Incident {incident.name} - {incident.incident_type}'
            )
            
            # Create activity for fleet manager
            incident.activity_schedule(
                'mail.mail_activity_data_todo',
                summary=f'Review incident {incident.name}',
                note=f'Severity: {incident.severity}\nType: {incident.incident_type}',
            )
        
        return True
    
    def action_investigate(self):
        """Start investigation"""
        for incident in self:
            if incident.state not in ('reported', 'under_investigation'):
                raise ValidationError(_('Only reported incidents can be investigated.'))
            
            incident.write({
                'state': 'under_investigation',
                'investigated_by': self.env.user.id,
                'investigation_date': fields.Date.today(),
            })
        
        return True
    
    def action_create_insurance_claim(self):
        """Create insurance claim (Requirement 6)"""
        self.ensure_one()
        
        if self.insurance_claim_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'fleet.insurance.claim',
                'res_id': self.insurance_claim_id.id,
                'view_mode': 'form',
                'target': 'current',
            }
        
        # Create new insurance claim
        claim = self.env['fleet.insurance.claim'].create({
            'vehicle_id': self.vehicle_id.id,
            'mdo_incident_id': self.id,
            'claim_date': fields.Date.today(),
            'claim_amount': self.estimated_repair_cost or 0.0,
            'description': f"""
Incident: {self.name}
Type: {dict(self._fields['incident_type'].selection)[self.incident_type]}
Severity: {dict(self._fields['severity'].selection)[self.severity]}

Machine Damage:
{self.machine_damage or 'N/A'}

Incident Description:
{self.description}
            """,
            'incident_date': self.incident_date,
        })
        
        self.write({
            'insurance_claim_id': claim.id,
            'insurance_claim_required': True,
            'insurance_claim_amount': self.estimated_repair_cost,
        })
        
        self.message_post(body=_('Insurance claim created: %s') % claim.name)
        
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'fleet.insurance.claim',
            'res_id': claim.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def action_create_maintenance_request(self):
        """Create maintenance request (Requirement 7 - Logistics to Maintenance Integration)"""
        self.ensure_one()
        
        if self.maintenance_request_id:
            return {
                'type': 'ir.actions.act_window',
                'res_model': 'maintenance.request',
                'res_id': self.maintenance_request_id.id,
                'view_mode': 'form',
                'target': 'current',
            }
        
        # Determine priority based on severity
        priority_map = {
            'minor': '1',
            'moderate': '2',
            'major': '3',
            'critical': '3',
        }
        priority = priority_map.get(self.severity, '2')
        
        # Create maintenance equipment if not exists
        equipment = self._get_or_create_equipment()
        
        # Create maintenance request
        maintenance = self.env['maintenance.request'].create({
            'name': f'Repair from {self.name}',
            'equipment_id': equipment,
            'description': f"""
=== INCIDENT DETAILS ===
Incident No: {self.name}
Incident Type: {dict(self._fields['incident_type'].selection)[self.incident_type]}
Severity: {dict(self._fields['severity'].selection)[self.severity]}
Date: {self.incident_date}
Location: {self.location_description}

=== DAMAGE DESCRIPTION ===
{self.machine_damage or 'No damage description provided'}

=== INCIDENT DESCRIPTION ===
{self.description}

=== PROBABLE CAUSE ===
{self.cause or 'Under investigation'}

=== COST ESTIMATE ===
Estimated Repair Cost: {self.currency_id.symbol}{self.estimated_repair_cost:,.2f}
Estimated Downtime: {self.downtime_days} days
            """,
            'priority': priority,
            'schedule_date': fields.Date.today(),
            'maintenance_type': 'corrective',
        })
        
        self.write({
            'maintenance_request_id': maintenance.id,
            'state': 'maintenance_pending',
        })
        
        # Update vehicle status to under maintenance
        self.vehicle_id.write({
            'vehicle_status': 'under_maintenance',
            'maintenance_note': f'Under repair due to incident: {self.name}',
        })
        
        # Create activity for maintenance team
        try:
            maintenance_manager = self.env.ref('maintenance.group_equipment_manager').users[0] if self.env.ref('maintenance.group_equipment_manager', False) else self.env.user
            maintenance.activity_schedule(
                'mail.mail_activity_data_todo',
                summary=f'Repair vehicle from incident {self.name}',
                note=f'Priority: {self.severity.upper()}\nEstimated Cost: {self.currency_id.symbol}{self.estimated_repair_cost:,.2f}',
                user_id=maintenance_manager.id,
            )
        except:
            pass  # Skip if maintenance module not fully configured
        
        self.message_post(body=_('Maintenance request created: %s') % maintenance.name)
        
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'maintenance.request',
            'res_id': maintenance.id,
            'view_mode': 'form',
            'target': 'current',
        }
    
    def _get_or_create_equipment(self):
        """Get or create maintenance equipment for the vehicle"""
        Equipment = self.env['maintenance.equipment']
        
        # Try to find existing equipment linked to vehicle
        equipment = Equipment.search([
            '|',
            ('vehicle_id', '=', self.vehicle_id.id),
            ('name', '=', self.vehicle_id.name),
        ], limit=1)
        
        if not equipment:
            # Get or create category
            try:
                category = self.env.ref('maintenance.equipment_cats1')  # Vehicle category
            except:
                category = Equipment.env['maintenance.equipment.category'].search([('name', '=', 'Vehicle')], limit=1)
                if not category:
                    category = Equipment.env['maintenance.equipment.category'].create({'name': 'Vehicle'})
            
            # Create equipment
            equipment = Equipment.create({
                'name': self.vehicle_id.name,
                'category_id': category.id,
                'vehicle_id': self.vehicle_id.id if hasattr(Equipment, 'vehicle_id') else False,
            })
        
        return equipment.id
    
    def action_resolve(self):
        """Mark incident as resolved"""
        for incident in self:
            if incident.state not in ('under_investigation', 'maintenance_pending', 'under_repair'):
                raise ValidationError(_('Only investigated or repaired incidents can be resolved.'))
            
            incident.write({'state': 'resolved'})
            
            # Update vehicle status back to available
            if incident.vehicle_id.vehicle_status == 'under_maintenance':
                incident.vehicle_id.write({
                    'vehicle_status': 'available',
                    'maintenance_note': False,
                })
        
        return True
    
    def action_close(self):
        """Close incident"""
        for incident in self:
            if incident.state != 'resolved':
                raise ValidationError(_('Only resolved incidents can be closed.'))
            
            incident.write({'state': 'closed'})
        
        return True
    
    def action_view_attachments(self):
        """View attachments"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Incident Photos/Documents',
            'res_model': 'ir.attachment',
            'domain': [('id', 'in', self.attachment_ids.ids)],
            'view_mode': 'kanban,tree,form',
            'target': 'current',
        }

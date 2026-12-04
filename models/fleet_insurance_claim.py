# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class FleetInsuranceClaim(models.Model):
    _name = 'fleet.insurance.claim'
    _description = 'Fleet Insurance Claim'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'claim_date desc, id desc'
    
    name = fields.Char(
        string='Claim No',
        required=True,
        default='New',
        copy=False,
        readonly=True,
        tracking=True
    )
    claim_date = fields.Date(
        string='Claim Date',
        required=True,
        default=fields.Date.context_today,
        tracking=True
    )
    incident_date = fields.Datetime(
        string='Incident Date',
        required=True
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company
    )
    
    # Vehicle
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        tracking=True
    )
    
    # Incident links
    accident_id = fields.Many2one(
        'top.fleet.accident',
        string='Accident Report'
    )
    mdo_incident_id = fields.Many2one(
        'mdo.incident',
        string='MDO Incident Report'
    )
    
    # Claim details
    claim_type = fields.Selection([
        ('own_damage', 'Own Damage'),
        ('third_party', 'Third Party Liability'),
        ('theft', 'Theft'),
        ('fire', 'Fire'),
        ('total_loss', 'Total Loss'),
        ('other', 'Other'),
    ], string='Claim Type', required=True, default='own_damage', tracking=True)
    
    description = fields.Text(
        string='Claim Description',
        required=True
    )
    
    # Insurance details
    insurance_company = fields.Char(string='Insurance Company')
    policy_number = fields.Char(string='Policy Number')
    
    # Financial
    claim_amount = fields.Monetary(
        string='Claim Amount',
        currency_field='currency_id',
        tracking=True
    )
    approved_amount = fields.Monetary(
        string='Approved Amount',
        currency_field='currency_id'
    )
    paid_amount = fields.Monetary(
        string='Paid Amount',
        currency_field='currency_id'
    )
    deductible_amount = fields.Monetary(
        string='Deductible',
        currency_field='currency_id'
    )
    net_claim_amount = fields.Monetary(
        string='Net Claim (after deductible)',
        compute='_compute_net_claim',
        store=True,
        currency_field='currency_id'
    )
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id
    )
    
    # Approval tracking
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted to Insurance'),
        ('under_review', 'Under Review'),
        ('approved', 'Approved'),
        ('partial', 'Partially Approved'),
        ('paid', 'Paid'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True)
    
    submitted_date = fields.Date(string='Submitted Date')
    approved_date = fields.Date(string='Approved Date')
    paid_date = fields.Date(string='Paid Date')
    rejected_date = fields.Date(string='Rejected Date')
    rejection_reason = fields.Text(string='Rejection Reason')
    
    # Documents
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'insurance_claim_attachment_rel',
        'claim_id',
        'attachment_id',
        string='Supporting Documents'
    )
    attachment_count = fields.Integer(
        string='Documents',
        compute='_compute_attachment_count'
    )
    
    # Notes
    notes = fields.Text(string='Notes')
    
    @api.depends('claim_amount', 'deductible_amount')
    def _compute_net_claim(self):
        for claim in self:
            claim.net_claim_amount = claim.claim_amount - claim.deductible_amount
    
    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for claim in self:
            claim.attachment_count = len(claim.attachment_ids)
    
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                date_str = fields.Date.today().strftime('%y%m%d')
                sequence = self.env['ir.sequence'].next_by_code('fleet.insurance.claim') or '001'
                vals['name'] = f'INS_{date_str}_{sequence}'
        return super().create(vals_list)
    
    def action_submit(self):
        """Submit claim to insurance"""
        for claim in self:
            if claim.state != 'draft':
                raise ValidationError(_('Only draft claims can be submitted.'))
            if not claim.claim_amount:
                raise ValidationError(_('Please enter claim amount.'))
            
            claim.write({
                'state': 'submitted',
                'submitted_date': fields.Date.today(),
            })
            
            claim.message_post(body=_('Claim submitted to insurance company.'))
        
        return True
    
    def action_approve(self):
        """Mark as approved by insurance"""
        for claim in self:
            if claim.state not in ('submitted', 'under_review'):
                raise ValidationError(_('Only submitted or under review claims can be approved.'))
            
            if not claim.approved_amount:
                claim.approved_amount = claim.claim_amount
            
            claim.write({
                'state': 'approved' if claim.approved_amount == claim.claim_amount else 'partial',
                'approved_date': fields.Date.today(),
            })
        
        return True
    
    def action_mark_paid(self):
        """Mark as paid"""
        for claim in self:
            if claim.state not in ('approved', 'partial'):
                raise ValidationError(_('Only approved claims can be marked as paid.'))
            
            if not claim.paid_amount:
                claim.paid_amount = claim.approved_amount
            
            claim.write({
                'state': 'paid',
                'paid_date': fields.Date.today(),
            })
        
        return True
    
    def action_reject(self):
        """Mark as rejected"""
        for claim in self:
            if claim.state in ('paid', 'cancelled'):
                raise ValidationError(_('Cannot reject paid or cancelled claims.'))
            
            claim.write({
                'state': 'rejected',
                'rejected_date': fields.Date.today(),
            })
        
        return True
    
    def action_cancel(self):
        """Cancel claim"""
        for claim in self:
            if claim.state == 'paid':
                raise ValidationError(_('Cannot cancel paid claims.'))
            claim.write({'state': 'cancelled'})
        return True
    
    def action_view_attachments(self):
        """View attachments"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Claim Documents',
            'res_model': 'ir.attachment',
            'domain': [('id', 'in', self.attachment_ids.ids)],
            'view_mode': 'kanban,tree,form',
            'target': 'current',
        }

"""
Job Model for DroneHire
"""
from datetime import datetime
from bson import ObjectId


class Job:
    """Job model for drone pilot job postings"""
    
    CATEGORIES = [
        'Real Estate Photography',
        'Wedding & Events',
        'Construction & Infrastructure',
        'Agriculture & Land Survey',
        'Film & Video Production',
        'Inspection Services',
        'Mapping & 3D Modeling',
        'Search & Rescue',
        'Environmental Monitoring',
        'Sports & Action',
        'Other'
    ]
    
    JOB_STATUSES = ['draft', 'open', 'in_progress', 'completed', 'cancelled']
    APPLICATION_STATUSES = ['pending', 'shortlisted', 'accepted', 'rejected']
    
    collection_name = 'jobs'
    
    @staticmethod
    def get_collection(db):
        """Get the jobs collection"""
        return db[Job.collection_name]
    
    @staticmethod
    def create_indexes(db):
        """Create indexes for better query performance"""
        collection = Job.get_collection(db)
        collection.create_index('client_id')
        collection.create_index('status')
        collection.create_index('category')
        collection.create_index('location')
        collection.create_index([('created_at', -1)])
        collection.create_index([
            ('title', 'text'),
            ('description', 'text'),
            ('location', 'text')
        ])
    
    @staticmethod
    def validate_job_data(data, is_update=False):
        """
        Validate job data
        
        Args:
            data: Dictionary containing job data
            is_update: Whether this is an update operation
            
        Returns:
            Tuple of (is_valid, errors)
        """
        errors = []
        
        if not is_update:
            # Required fields for new jobs
            required_fields = ['title', 'description', 'category', 'location', 'start_date']
            for field in required_fields:
                if not data.get(field):
                    errors.append(f'{field.replace("_", " ").title()} is required')
        
        # Validate category
        if data.get('category') and data['category'] not in Job.CATEGORIES:
            errors.append('Invalid category')
        
        # Validate status
        if data.get('status') and data['status'] not in Job.JOB_STATUSES:
            errors.append('Invalid status')
        
        return len(errors) == 0, errors
    
    @staticmethod
    def create_job_document(data, client_id):
        """
        Create a job document for MongoDB
        
        Args:
            data: Dictionary containing job data
            client_id: ID of the client creating the job
            
        Returns:
            Dictionary ready for MongoDB insertion
        """
        now = datetime.utcnow()
        
        # Parse dates
        start_date = data.get('start_date')
        if isinstance(start_date, str):
            try:
                start_date = datetime.fromisoformat(start_date.replace('Z', '+00:00'))
            except:
                start_date = datetime.strptime(start_date, '%Y-%m-%d')
        
        deadline = data.get('deadline')
        if deadline and isinstance(deadline, str):
            try:
                deadline = datetime.fromisoformat(deadline.replace('Z', '+00:00'))
            except:
                try:
                    deadline = datetime.strptime(deadline, '%Y-%m-%d')
                except:
                    deadline = None
        
        return {
            # Basic Information
            'title': data.get('title', '').strip(),
            'description': data.get('description', '').strip(),
            'category': data.get('category'),
            
            # Location Details
            'location': data.get('location', '').strip(),
            'coordinates': data.get('coordinates'),
            
            # Timeline
            'start_date': start_date,
            'deadline': deadline,
            
            # Requirements
            'requirements': data.get('requirements', '').strip() if data.get('requirements') else None,
            
            # Status & Ownership
            'client_id': ObjectId(client_id) if isinstance(client_id, str) else client_id,
            'status': data.get('status', 'open'),
            
            # Applications & Hiring
            'applications': [],
            'hired_pilots': [],
            
            # Metadata
            'views': 0,
            'featured': False,
            'tags': data.get('tags', []),
            
            # Timestamps
            'created_at': now,
            'updated_at': now
        }
    
    @staticmethod
    def format_job_response(job, include_applications=False):
        """
        Format job document for API response
        
        Args:
            job: Job document from MongoDB
            include_applications: Whether to include full application details
            
        Returns:
            Dictionary formatted for JSON response
        """
        if not job:
            return None
        
        response = {
            '_id': str(job['_id']),
            'title': job.get('title'),
            'description': job.get('description'),
            'category': job.get('category'),
            'location': job.get('location'),
            'coordinates': job.get('coordinates'),
            'start_date': job['start_date'].isoformat() if job.get('start_date') else None,
            'deadline': job['deadline'].isoformat() if job.get('deadline') else None,
            'requirements': job.get('requirements'),
            'client_id': str(job['client_id']) if job.get('client_id') else None,
            'status': job.get('status', 'open'),
            'views': job.get('views', 0),
            'featured': job.get('featured', False),
            'tags': job.get('tags', []),
            'application_count': len(job.get('applications', [])),
            'hired_count': len(job.get('hired_pilots', [])),
            'created_at': job['created_at'].isoformat() if job.get('created_at') else None,
            'updated_at': job['updated_at'].isoformat() if job.get('updated_at') else None
        }
        
        if include_applications:
            response['applications'] = [
                {
                    '_id': str(app.get('_id', '')),
                    'pilot_id': str(app['pilot_id']) if app.get('pilot_id') else None,
                    'cover_letter': app.get('cover_letter'),
                    'proposed_budget': app.get('proposed_budget'),
                    'proposed_timeline': app.get('proposed_timeline'),
                    'status': app.get('status', 'pending'),
                    'applied_at': app['applied_at'].isoformat() if app.get('applied_at') else None
                }
                for app in job.get('applications', [])
            ]
            response['hired_pilots'] = [
                {
                    'pilot_id': str(hp['pilot_id']) if hp.get('pilot_id') else None,
                    'hired_at': hp['hired_at'].isoformat() if hp.get('hired_at') else None,
                    'agreed_budget': hp.get('agreed_budget'),
                    'agreed_timeline': hp.get('agreed_timeline')
                }
                for hp in job.get('hired_pilots', [])
            ]
        
        # Include client info if populated
        if job.get('client_info'):
            response['client'] = job['client_info']
        
        return response
    
    @staticmethod
    def is_accepting_applications(job):
        """Check if job is still accepting applications"""
        if job.get('status') != 'open':
            return False
        if job.get('deadline') and datetime.utcnow() > job['deadline']:
            return False
        return True
    
    @staticmethod
    def has_applied(job, pilot_id):
        """Check if a pilot has already applied to this job"""
        pilot_oid = ObjectId(pilot_id) if isinstance(pilot_id, str) else pilot_id
        return any(
            app.get('pilot_id') == pilot_oid
            for app in job.get('applications', [])
        )
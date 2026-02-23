"""
Job Routes for DroneHire API
"""
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from bson import ObjectId
from bson.errors import InvalidId
from datetime import datetime
from models.job import Job

jobs_bp = Blueprint('jobs', __name__, url_prefix='/api/jobs')


def get_db():
    """Get database instance from app context"""
    return current_app.db


def get_user_by_id(db, user_id):
    """Get user by ID"""
    try:
        return db.users.find_one({'_id': ObjectId(user_id)})
    except InvalidId:
        return None


# ----- Job CRUD Operations -----

@jobs_bp.route('', methods=['POST'])
@jwt_required()
def create_job():
    """
    Create a new job posting
    
    Only clients can post jobs
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        # Get current user
        user = get_user_by_id(db, current_user_id)
        if not user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
        
        # Verify user is a client
        if user.get('userType') != 'client':
            return jsonify({
                'success': False,
                'message': 'Only clients can post jobs'
            }), 403
        
        data = request.get_json()
        
        # Validate job data
        is_valid, errors = Job.validate_job_data(data)
        if not is_valid:
            return jsonify({
                'success': False,
                'message': ', '.join(errors)
            }), 400
        
        # Create job document
        job_doc = Job.create_job_document(data, current_user_id)
        
        # Insert into database
        result = Job.get_collection(db).insert_one(job_doc)
        job_doc['_id'] = result.inserted_id
        
        # Add client info to response
        job_doc['client_info'] = {
            '_id': str(user['_id']),
            'name': user.get('name'),
            'email': user.get('email'),
            'company': user.get('company')
        }
        
        return jsonify({
            'success': True,
            'message': 'Job posted successfully',
            'job': Job.format_job_response(job_doc)
        }), 201
        
    except Exception as e:
        current_app.logger.error(f'Create job error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while creating job'
        }), 500


@jobs_bp.route('', methods=['GET'])
def get_all_jobs():
    """
    Get all open jobs with optional filters
    
    Query Parameters:
        - page: Page number (default: 1)
        - limit: Items per page (default: 10)
        - category: Filter by category
        - location: Filter by location (partial match)
        - sort_by: Field to sort by (default: created_at)
        - sort_order: asc or desc (default: desc)
        - search: Text search query
    """
    try:
        db = get_db()
        
        # Parse query parameters
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 10))
        category = request.args.get('category')
        location = request.args.get('location')
        sort_by = request.args.get('sort_by', 'created_at')
        sort_order = request.args.get('sort_order', 'desc')
        search = request.args.get('search')
        
        # Build query
        query = {'status': 'open'}
        
        if category:
            query['category'] = category
        
        if location:
            query['location'] = {'$regex': location, '$options': 'i'}
        
        if search:
            query['$text'] = {'$search': search}
        
        # Sort options
        sort_direction = 1 if sort_order == 'asc' else -1
        
        # Execute query with pagination
        collection = Job.get_collection(db)
        skip = (page - 1) * limit
        
        # Aggregation pipeline to include client info
        pipeline = [
            {'$match': query},
            {'$sort': {sort_by: sort_direction}},
            {'$skip': skip},
            {'$limit': limit},
            {
                '$lookup': {
                    'from': 'users',
                    'localField': 'client_id',
                    'foreignField': '_id',
                    'as': 'client_data'
                }
            },
            {
                '$addFields': {
                    'client_info': {
                        '$cond': {
                            'if': {'$gt': [{'$size': '$client_data'}, 0]},
                            'then': {
                                '_id': {'$toString': {'$arrayElemAt': ['$client_data._id', 0]}},
                                'name': {'$arrayElemAt': ['$client_data.name', 0]},
                                'email': {'$arrayElemAt': ['$client_data.email', 0]},
                                'company': {'$arrayElemAt': ['$client_data.company', 0]},
                                'profile_image': {'$arrayElemAt': ['$client_data.profile_image', 0]}
                            },
                            'else': None
                        }
                    }
                }
            },
            {'$project': {'client_data': 0}}
        ]
        
        jobs = list(collection.aggregate(pipeline))
        total = collection.count_documents(query)
        
        return jsonify({
            'success': True,
            'jobs': [Job.format_job_response(job) for job in jobs],
            'pagination': {
                'current_page': page,
                'total_pages': (total + limit - 1) // limit,
                'total_jobs': total,
                'has_more': page * limit < total
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get jobs error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while fetching jobs'
        }), 500


@jobs_bp.route('/my-jobs', methods=['GET'])
@jwt_required()
def get_my_jobs():
    """
    Get jobs posted by the logged-in client
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        # Parse query parameters
        status = request.args.get('status')
        page = int(request.args.get('page', 1))
        limit = int(request.args.get('limit', 20))
        
        # Build query
        query = {'client_id': ObjectId(current_user_id)}
        if status:
            query['status'] = status
        
        # Execute query
        collection = Job.get_collection(db)
        skip = (page - 1) * limit
        
        jobs = list(collection.find(query)
                    .sort('created_at', -1)
                    .skip(skip)
                    .limit(limit))
        
        total = collection.count_documents(query)
        
        # Get pilot info for applications and hired pilots
        for job in jobs:
            # Get pilot info for applications
            pilot_ids = [app.get('pilot_id') for app in job.get('applications', []) if app.get('pilot_id')]
            pilot_ids.extend([hp.get('pilot_id') for hp in job.get('hired_pilots', []) if hp.get('pilot_id')])
            
            if pilot_ids:
                pilots = {
                    p['_id']: {
                        '_id': str(p['_id']),
                        'name': p.get('name'),
                        'email': p.get('email'),
                        'profile_image': p.get('profile_image'),
                        'rating': p.get('rating')
                    }
                    for p in db.users.find({'_id': {'$in': pilot_ids}})
                }
                
                for app in job.get('applications', []):
                    if app.get('pilot_id') and app['pilot_id'] in pilots:
                        app['pilot_info'] = pilots[app['pilot_id']]
                
                for hp in job.get('hired_pilots', []):
                    if hp.get('pilot_id') and hp['pilot_id'] in pilots:
                        hp['pilot_info'] = pilots[hp['pilot_id']]
        
        return jsonify({
            'success': True,
            'jobs': [Job.format_job_response(job, include_applications=True) for job in jobs],
            'pagination': {
                'current_page': page,
                'total_pages': (total + limit - 1) // limit,
                'total_jobs': total
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get my jobs error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while fetching your jobs'
        }), 500


@jobs_bp.route('/<job_id>', methods=['GET'])
def get_job(job_id):
    """
    Get a single job by ID
    """
    try:
        db = get_db()
        
        try:
            job_oid = ObjectId(job_id)
        except InvalidId:
            return jsonify({
                'success': False,
                'message': 'Invalid job ID'
            }), 400
        
        collection = Job.get_collection(db)
        
        # Aggregation to include client info
        pipeline = [
            {'$match': {'_id': job_oid}},
            {
                '$lookup': {
                    'from': 'users',
                    'localField': 'client_id',
                    'foreignField': '_id',
                    'as': 'client_data'
                }
            },
            {
                '$addFields': {
                    'client_info': {
                        '$cond': {
                            'if': {'$gt': [{'$size': '$client_data'}, 0]},
                            'then': {
                                '_id': {'$toString': {'$arrayElemAt': ['$client_data._id', 0]}},
                                'name': {'$arrayElemAt': ['$client_data.name', 0]},
                                'email': {'$arrayElemAt': ['$client_data.email', 0]},
                                'company': {'$arrayElemAt': ['$client_data.company', 0]},
                                'profile_image': {'$arrayElemAt': ['$client_data.profile_image', 0]},
                                'created_at': {'$arrayElemAt': ['$client_data.created_at', 0]}
                            },
                            'else': None
                        }
                    }
                }
            },
            {'$project': {'client_data': 0}}
        ]
        
        jobs = list(collection.aggregate(pipeline))
        
        if not jobs:
            return jsonify({
                'success': False,
                'message': 'Job not found'
            }), 404
        
        job = jobs[0]
        
        # Increment view count
        collection.update_one(
            {'_id': job_oid},
            {'$inc': {'views': 1}}
        )
        job['views'] = job.get('views', 0) + 1
        
        return jsonify({
            'success': True,
            'job': Job.format_job_response(job, include_applications=True)
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get job error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while fetching job'
        }), 500


@jobs_bp.route('/<job_id>', methods=['PUT'])
@jwt_required()
def update_job(job_id):
    """
    Update a job posting
    
    Only the job owner can update
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        try:
            job_oid = ObjectId(job_id)
        except InvalidId:
            return jsonify({
                'success': False,
                'message': 'Invalid job ID'
            }), 400
        
        collection = Job.get_collection(db)
        job = collection.find_one({'_id': job_oid})
        
        if not job:
            return jsonify({
                'success': False,
                'message': 'Job not found'
            }), 404
        
        # Check ownership
        if str(job['client_id']) != current_user_id:
            return jsonify({
                'success': False,
                'message': 'Not authorized to update this job'
            }), 403
        
        data = request.get_json()
        
        # Validate update data
        is_valid, errors = Job.validate_job_data(data, is_update=True)
        if not is_valid:
            return jsonify({
                'success': False,
                'message': ', '.join(errors)
            }), 400
        
        # Fields that can be updated
        allowed_fields = [
            'title', 'description', 'category', 'location',
            'start_date', 'deadline', 'requirements', 'status'
        ]
        
        # Build update document
        updates = {'updated_at': datetime.utcnow()}
        
        for field in allowed_fields:
            # Convert camelCase from frontend to snake_case
            camel_field = ''.join(
                word.capitalize() if i > 0 else word
                for i, word in enumerate(field.split('_'))
            )
            
            value = data.get(field) or data.get(camel_field)
            
            if value is not None:
                # Handle date fields
                if field in ['start_date', 'deadline'] and isinstance(value, str):
                    try:
                        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
                    except:
                        try:
                            value = datetime.strptime(value, '%Y-%m-%d')
                        except:
                            continue
                
                updates[field] = value
        
        # Update the job
        collection.update_one(
            {'_id': job_oid},
            {'$set': updates}
        )
        
        # Get updated job
        updated_job = collection.find_one({'_id': job_oid})
        
        return jsonify({
            'success': True,
            'message': 'Job updated successfully',
            'job': Job.format_job_response(updated_job)
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Update job error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while updating job'
        }), 500


@jobs_bp.route('/<job_id>', methods=['DELETE'])
@jwt_required()
def delete_job(job_id):
    """
    Delete a job posting
    
    Only the job owner can delete
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        try:
            job_oid = ObjectId(job_id)
        except InvalidId:
            return jsonify({
                'success': False,
                'message': 'Invalid job ID'
            }), 400
        
        collection = Job.get_collection(db)
        job = collection.find_one({'_id': job_oid})
        
        if not job:
            return jsonify({
                'success': False,
                'message': 'Job not found'
            }), 404
        
        # Check ownership
        if str(job['client_id']) != current_user_id:
            return jsonify({
                'success': False,
                'message': 'Not authorized to delete this job'
            }), 403
        
        # Delete the job
        collection.delete_one({'_id': job_oid})
        
        return jsonify({
            'success': True,
            'message': 'Job deleted successfully'
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Delete job error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while deleting job'
        }), 500


# ----- Application Management -----

@jobs_bp.route('/<job_id>/apply', methods=['POST'])
@jwt_required()
def apply_to_job(job_id):
    """
    Apply to a job
    
    Only pilots can apply
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        # Get current user
        user = get_user_by_id(db, current_user_id)
        if not user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
        
        # Verify user is a pilot
        if user.get('userType') != 'pilot':
            return jsonify({
                'success': False,
                'message': 'Only pilots can apply to jobs'
            }), 403
        
        try:
            job_oid = ObjectId(job_id)
        except InvalidId:
            return jsonify({
                'success': False,
                'message': 'Invalid job ID'
            }), 400
        
        collection = Job.get_collection(db)
        job = collection.find_one({'_id': job_oid})
        
        if not job:
            return jsonify({
                'success': False,
                'message': 'Job not found'
            }), 404
        
        # Check if job is accepting applications
        if not Job.is_accepting_applications(job):
            return jsonify({
                'success': False,
                'message': 'This job is no longer accepting applications'
            }), 400
        
        # Check if already applied
        if Job.has_applied(job, current_user_id):
            return jsonify({
                'success': False,
                'message': 'You have already applied to this job'
            }), 400
        
        data = request.get_json() or {}
        
        # Create application
        application = {
            '_id': ObjectId(),
            'pilot_id': ObjectId(current_user_id),
            'cover_letter': data.get('cover_letter', '').strip() if data.get('cover_letter') else None,
            'proposed_budget': float(data['proposed_budget']) if data.get('proposed_budget') else None,
            'proposed_timeline': data.get('proposed_timeline', '').strip() if data.get('proposed_timeline') else None,
            'status': 'pending',
            'applied_at': datetime.utcnow()
        }
        
        # Add application to job
        collection.update_one(
            {'_id': job_oid},
            {
                '$push': {'applications': application},
                '$set': {'updated_at': datetime.utcnow()}
            }
        )
        
        return jsonify({
            'success': True,
            'message': 'Application submitted successfully'
        }), 201
        
    except Exception as e:
        current_app.logger.error(f'Apply to job error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while applying to job'
        }), 500


@jobs_bp.route('/<job_id>/applications/<application_id>', methods=['PUT'])
@jwt_required()
def update_application(job_id, application_id):
    """
    Update application status (shortlist, accept, reject)
    
    Only the job owner can manage applications
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        try:
            job_oid = ObjectId(job_id)
            app_oid = ObjectId(application_id)
        except InvalidId:
            return jsonify({
                'success': False,
                'message': 'Invalid ID'
            }), 400
        
        collection = Job.get_collection(db)
        job = collection.find_one({'_id': job_oid})
        
        if not job:
            return jsonify({
                'success': False,
                'message': 'Job not found'
            }), 404
        
        # Check ownership
        if str(job['client_id']) != current_user_id:
            return jsonify({
                'success': False,
                'message': 'Not authorized to manage applications for this job'
            }), 403
        
        # Find the application
        application = None
        for app in job.get('applications', []):
            if app.get('_id') == app_oid:
                application = app
                break
        
        if not application:
            return jsonify({
                'success': False,
                'message': 'Application not found'
            }), 404
        
        data = request.get_json()
        status = data.get('status')
        
        if status not in Job.APPLICATION_STATUSES:
            return jsonify({
                'success': False,
                'message': 'Invalid status'
            }), 400
        
        # Update application status
        update_query = {
            '$set': {
                'applications.$.status': status,
                'updated_at': datetime.utcnow()
            }
        }
        
        # If accepted, add to hired pilots and potentially update job status
        if status == 'accepted':
            hired_pilot = {
                'pilot_id': application['pilot_id'],
                'hired_at': datetime.utcnow(),
                'agreed_budget': application.get('proposed_budget'),
                'agreed_timeline': application.get('proposed_timeline')
            }
            update_query['$push'] = {'hired_pilots': hired_pilot}
            
            # Update job status if first hire
            if job.get('status') == 'open':
                update_query['$set']['status'] = 'in_progress'
        
        collection.update_one(
            {'_id': job_oid, 'applications._id': app_oid},
            update_query
        )
        
        return jsonify({
            'success': True,
            'message': f'Application {status} successfully'
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Update application error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while updating application'
        }), 500


# ----- Utility Routes -----

@jobs_bp.route('/categories', methods=['GET'])
def get_categories():
    """
    Get list of all categories with job counts
    """
    try:
        db = get_db()
        collection = Job.get_collection(db)
        
        # Get job count per category
        pipeline = [
            {'$match': {'status': 'open'}},
            {'$group': {'_id': '$category', 'count': {'$sum': 1}}}
        ]
        
        category_counts = {doc['_id']: doc['count'] for doc in collection.aggregate(pipeline)}
        
        categories = [
            {
                'name': cat,
                'count': category_counts.get(cat, 0)
            }
            for cat in Job.CATEGORIES
        ]
        
        return jsonify({
            'success': True,
            'categories': categories
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get categories error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while fetching categories'
        }), 500


@jobs_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_job_stats():
    """
    Get job statistics for the current client
    """
    try:
        db = get_db()
        current_user_id = get_jwt_identity()
        
        collection = Job.get_collection(db)
        
        # Aggregation for stats
        pipeline = [
            {'$match': {'client_id': ObjectId(current_user_id)}},
            {
                '$group': {
                    '_id': None,
                    'total_jobs': {'$sum': 1},
                    'active_jobs': {
                        '$sum': {'$cond': [{'$eq': ['$status', 'open']}, 1, 0]}
                    },
                    'in_progress_jobs': {
                        '$sum': {'$cond': [{'$eq': ['$status', 'in_progress']}, 1, 0]}
                    },
                    'completed_jobs': {
                        '$sum': {'$cond': [{'$eq': ['$status', 'completed']}, 1, 0]}
                    },
                    'total_applications': {'$sum': {'$size': '$applications'}},
                    'total_hired': {'$sum': {'$size': '$hired_pilots'}},
                    'total_views': {'$sum': '$views'}
                }
            }
        ]
        
        stats = list(collection.aggregate(pipeline))
        
        if stats:
            stats = stats[0]
            del stats['_id']
        else:
            stats = {
                'total_jobs': 0,
                'active_jobs': 0,
                'in_progress_jobs': 0,
                'completed_jobs': 0,
                'total_applications': 0,
                'total_hired': 0,
                'total_views': 0
            }
        
        return jsonify({
            'success': True,
            'stats': stats
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get job stats error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'Server error while fetching stats'
        }), 500
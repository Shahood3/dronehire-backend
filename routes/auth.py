"""
Authentication Routes for DroneHire Application
"""
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    get_jwt
)
from datetime import datetime
from models.user import User

# Create Blueprint
auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')


def get_user_model():
    """Get User model instance with current database connection"""
    return User(current_app.db)


@auth_bp.route('/register', methods=['POST'])
def register():
    """
    Register a new user (pilot or client)
    
    Request Body:
        {
            "userType": "pilot" | "client",
            "name": "string",
            "email": "string",
            "phone": "string",
            "password": "string",
            "location": "string",
            // For pilots:
            "experience": "string",
            "droneTypes": "string (comma-separated)",
            "certifications": "string (comma-separated)",
            // For clients:
            "companyName": "string",
            "industry": "string"
        }
    
    Returns:
        201: User created successfully with tokens
        400: Validation error
        409: Email already exists
        500: Server error
    """
    try:
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['userType', 'name', 'email', 'phone', 'password']
        missing_fields = [field for field in required_fields if not data.get(field)]
        
        if missing_fields:
            return jsonify({
                'success': False,
                'message': f'Missing required fields: {", ".join(missing_fields)}'
            }), 400
        
        # Validate user type
        if data['userType'] not in ['pilot', 'client']:
            return jsonify({
                'success': False,
                'message': 'Invalid user type. Must be "pilot" or "client"'
            }), 400
        
        # Validate email format
        email = data['email'].lower().strip()
        if not _is_valid_email(email):
            return jsonify({
                'success': False,
                'message': 'Please enter a valid email address'
            }), 400
        
        # Validate phone format
        phone = data['phone']
        if not _is_valid_phone(phone):
            return jsonify({
                'success': False,
                'message': 'Please enter a valid 10-digit phone number'
            }), 400
        
        # Validate password strength
        password = data['password']
        if len(password) < 6:
            return jsonify({
                'success': False,
                'message': 'Password must be at least 6 characters'
            }), 400
        
        # Validate location for pilots
        if data['userType'] == 'pilot' and not data.get('location'):
            return jsonify({
                'success': False,
                'message': 'Location is required for pilots'
            }), 400
        
        user_model = get_user_model()
        
        # Check if email already exists
        if user_model.email_exists(email):
            return jsonify({
                'success': False,
                'message': 'An account with this email already exists'
            }), 409
        
        # Check if phone already exists
        if user_model.phone_exists(phone):
            return jsonify({
                'success': False,
                'message': 'An account with this phone number already exists'
            }), 409
        
        # Create user
        user = user_model.create(data)
        
        # Generate tokens
        access_token = create_access_token(
            identity=user['_id'],
            additional_claims={'userType': user['userType']}
        )
        refresh_token = create_refresh_token(identity=user['_id'])
        
        return jsonify({
            'success': True,
            'message': 'Account created successfully',
            'data': {
                'user': user,
                'accessToken': access_token,
                'refreshToken': refresh_token
            }
        }), 201
        
    except Exception as e:
        current_app.logger.error(f'Registration error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred during registration. Please try again.'
        }), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    """
    Login user with email and password
    
    Request Body:
        {
            "email": "string",
            "password": "string"
        }
    
    Returns:
        200: Login successful with tokens
        400: Validation error
        401: Invalid credentials
        403: Account disabled
        500: Server error
    """
    try:
        data = request.get_json()
        
        # Validate required fields
        if not data.get('email') or not data.get('password'):
            return jsonify({
                'success': False,
                'message': 'Email and password are required'
            }), 400
        
        email = data['email'].lower().strip()
        password = data['password']
        
        user_model = get_user_model()
        
        # Find user by email
        user = user_model.find_by_email(email)
        
        if not user:
            return jsonify({
                'success': False,
                'message': 'Invalid email or password'
            }), 401
        
        # Check if account is active
        if not user.get('isActive', True):
            return jsonify({
                'success': False,
                'message': 'Your account has been disabled. Please contact support.'
            }), 403
        
        # Verify password
        if not user_model.verify_password(user, password):
            return jsonify({
                'success': False,
                'message': 'Invalid email or password'
            }), 401
        
        # Generate tokens
        user_id = str(user['_id'])
        access_token = create_access_token(
            identity=user_id,
            additional_claims={'userType': user['userType']}
        )
        refresh_token = create_refresh_token(identity=user_id)
        
        # Serialize user data
        user_data = User._serialize_user(user)
        
        return jsonify({
            'success': True,
            'message': 'Login successful',
            'data': {
                'user': user_data,
                'accessToken': access_token,
                'refreshToken': refresh_token
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Login error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred during login. Please try again.'
        }), 500


@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh():
    """
    Refresh access token using refresh token
    
    Headers:
        Authorization: Bearer <refresh_token>
    
    Returns:
        200: New access token
        401: Invalid refresh token
        500: Server error
    """
    try:
        user_id = get_jwt_identity()
        
        user_model = get_user_model()
        user = user_model.find_by_id(user_id)
        
        if not user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 401
        
        if not user.get('isActive', True):
            return jsonify({
                'success': False,
                'message': 'Account has been disabled'
            }), 403
        
        # Generate new access token
        access_token = create_access_token(
            identity=user_id,
            additional_claims={'userType': user['userType']}
        )
        
        return jsonify({
            'success': True,
            'data': {
                'accessToken': access_token
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Token refresh error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred. Please login again.'
        }), 500


@auth_bp.route('/me', methods=['GET'])
@jwt_required()
def get_current_user():
    """
    Get current authenticated user's profile
    
    Headers:
        Authorization: Bearer <access_token>
    
    Returns:
        200: User profile data
        401: Not authenticated
        404: User not found
        500: Server error
    """
    try:
        user_id = get_jwt_identity()
        
        user_model = get_user_model()
        user = user_model.find_by_id(user_id)
        
        if not user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
        
        user_data = User._serialize_user(user)
        
        return jsonify({
            'success': True,
            'data': {
                'user': user_data
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Get user error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred. Please try again.'
        }), 500


@auth_bp.route('/me', methods=['PUT'])
@jwt_required()
def update_current_user():
    """
    Update current authenticated user's profile
    
    Headers:
        Authorization: Bearer <access_token>
    
    Request Body:
        {
            "name": "string",
            "phone": "string",
            "location": "string",
            // ... other updatable fields
        }
    
    Returns:
        200: Updated user profile
        400: Validation error
        401: Not authenticated
        404: User not found
        500: Server error
    """
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        user_model = get_user_model()
        
        # Check if user exists
        existing_user = user_model.find_by_id(user_id)
        if not existing_user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
        
        # Validate phone if being updated
        if 'phone' in data and data['phone']:
            if not _is_valid_phone(data['phone']):
                return jsonify({
                    'success': False,
                    'message': 'Please enter a valid 10-digit phone number'
                }), 400
            
            # Check if phone is already used by another user
            phone_user = user_model.find_by_phone(data['phone'])
            if phone_user and str(phone_user['_id']) != user_id:
                return jsonify({
                    'success': False,
                    'message': 'This phone number is already in use'
                }), 409
        
        # Update user
        updated_user = user_model.update(user_id, data)
        
        if not updated_user:
            return jsonify({
                'success': False,
                'message': 'Failed to update profile'
            }), 500
        
        return jsonify({
            'success': True,
            'message': 'Profile updated successfully',
            'data': {
                'user': updated_user
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Update user error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred. Please try again.'
        }), 500


@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    """
    Change current user's password
    
    Headers:
        Authorization: Bearer <access_token>
    
    Request Body:
        {
            "currentPassword": "string",
            "newPassword": "string"
        }
    
    Returns:
        200: Password changed successfully
        400: Validation error
        401: Invalid current password
        500: Server error
    """
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        # Validate required fields
        if not data.get('currentPassword') or not data.get('newPassword'):
            return jsonify({
                'success': False,
                'message': 'Current password and new password are required'
            }), 400
        
        # Validate new password strength
        if len(data['newPassword']) < 6:
            return jsonify({
                'success': False,
                'message': 'New password must be at least 6 characters'
            }), 400
        
        user_model = get_user_model()
        
        # Get user
        user = user_model.find_by_id(user_id)
        if not user:
            return jsonify({
                'success': False,
                'message': 'User not found'
            }), 404
        
        # Verify current password
        if not user_model.verify_password(user, data['currentPassword']):
            return jsonify({
                'success': False,
                'message': 'Current password is incorrect'
            }), 401
        
        # Update password
        if user_model.update_password(user_id, data['newPassword']):
            return jsonify({
                'success': True,
                'message': 'Password changed successfully'
            }), 200
        else:
            return jsonify({
                'success': False,
                'message': 'Failed to change password'
            }), 500
        
    except Exception as e:
        current_app.logger.error(f'Change password error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred. Please try again.'
        }), 500


@auth_bp.route('/logout', methods=['POST'])
@jwt_required()
def logout():
    """
    Logout current user (client-side should discard tokens)
    
    Note: JWT tokens are stateless, so actual invalidation would require
    a token blacklist implementation. For now, this just confirms logout.
    
    Returns:
        200: Logout successful
    """
    # In a production app, you might want to add the token to a blacklist
    # For now, the client should just discard the tokens
    return jsonify({
        'success': True,
        'message': 'Logged out successfully'
    }), 200


@auth_bp.route('/check-email', methods=['POST'])
def check_email():
    """
    Check if an email is already registered
    
    Request Body:
        {
            "email": "string"
        }
    
    Returns:
        200: { exists: boolean }
    """
    try:
        data = request.get_json()
        
        if not data.get('email'):
            return jsonify({
                'success': False,
                'message': 'Email is required'
            }), 400
        
        user_model = get_user_model()
        exists = user_model.email_exists(data['email'])
        
        return jsonify({
            'success': True,
            'data': {
                'exists': exists
            }
        }), 200
        
    except Exception as e:
        current_app.logger.error(f'Check email error: {str(e)}')
        return jsonify({
            'success': False,
            'message': 'An error occurred'
        }), 500


# Helper functions
def _is_valid_email(email):
    """Validate email format"""
    import re
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None


def _is_valid_phone(phone):
    """Validate phone number (10 digits)"""
    digits = ''.join(filter(str.isdigit, phone))
    return len(digits) == 10
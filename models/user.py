"""
User Model for DroneHire Application
"""
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from bson import ObjectId


class User:
    """User model for drone pilots and clients"""
    
    COLLECTION_NAME = 'users'
    
    # User types
    TYPE_PILOT = 'pilot'
    TYPE_CLIENT = 'client'
    TYPE_ADMIN = 'admin'
    
    def __init__(self, db):
        self.collection = db[self.COLLECTION_NAME]
    
    def create_indexes(self):
        """Create necessary indexes for the users collection"""
        self.collection.create_index('email', unique=True)
        self.collection.create_index('phone')
        self.collection.create_index('userType')
        self.collection.create_index('location')
        self.collection.create_index('createdAt')
    
    def create(self, user_data):
        """
        Create a new user
        
        Args:
            user_data (dict): User data containing:
                - userType: 'pilot' or 'client'
                - name: Full name
                - email: Email address
                - phone: Phone number
                - password: Plain text password (will be hashed)
                - location: User location
                - For pilots: experience, droneTypes, certifications
                - For clients: companyName, industry
        
        Returns:
            dict: Created user document (without password)
        """
        # Hash the password
        hashed_password = generate_password_hash(user_data['password'])
        
        # Base user document
        user_doc = {
            'userType': user_data['userType'],
            'name': user_data['name'],
            'email': user_data['email'].lower().strip(),
            'phone': user_data['phone'],
            'password': hashed_password,
            'location': user_data.get('location', ''),
            'isVerified': False,
            'isActive': True,
            'profileComplete': False,
            'avatar': None,
            'createdAt': datetime.utcnow(),
            'updatedAt': datetime.utcnow()
        }
        
        # Add pilot-specific fields
        if user_data['userType'] == self.TYPE_PILOT:
            user_doc.update({
                'experience': user_data.get('experience', ''),
                'droneTypes': self._parse_comma_separated(user_data.get('droneTypes', '')),
                'certifications': self._parse_comma_separated(user_data.get('certifications', '')),
                'portfolio': [],
                'skills': [],
                'hourlyRate': None,
                'availability': 'available',
                'rating': 0,
                'totalReviews': 0,
                'completedJobs': 0,
                'bio': ''
            })
        
        # Add client-specific fields
        elif user_data['userType'] == self.TYPE_CLIENT:
            user_doc.update({
                'companyName': user_data.get('companyName', ''),
                'industry': user_data.get('industry', ''),
                'jobsPosted': 0,
                'totalSpent': 0
            })
        
        # Insert the user
        result = self.collection.insert_one(user_doc)
        
        # Return user without password
        user_doc['_id'] = result.inserted_id
        del user_doc['password']
        
        return self._serialize_user(user_doc)
    
    def find_by_email(self, email):
        """
        Find a user by email address
        
        Args:
            email (str): Email address to search for
        
        Returns:
            dict or None: User document if found, None otherwise
        """
        return self.collection.find_one({'email': email.lower().strip()})
    
    def find_by_id(self, user_id):
        """
        Find a user by ID
        
        Args:
            user_id (str): User ID
        
        Returns:
            dict or None: User document if found, None otherwise
        """
        try:
            return self.collection.find_one({'_id': ObjectId(user_id)})
        except Exception:
            return None
    
    def find_by_phone(self, phone):
        """
        Find a user by phone number
        
        Args:
            phone (str): Phone number to search for
        
        Returns:
            dict or None: User document if found, None otherwise
        """
        # Normalize phone number (remove non-digits)
        normalized_phone = ''.join(filter(str.isdigit, phone))
        return self.collection.find_one({'phone': {'$regex': normalized_phone}})
    
    def verify_password(self, user, password):
        """
        Verify a user's password
        
        Args:
            user (dict): User document
            password (str): Plain text password to verify
        
        Returns:
            bool: True if password matches, False otherwise
        """
        return check_password_hash(user['password'], password)
    
    def update(self, user_id, update_data):
        """
        Update a user's information
        
        Args:
            user_id (str): User ID
            update_data (dict): Fields to update
        
        Returns:
            dict or None: Updated user document if successful
        """
        # Remove sensitive fields that shouldn't be updated directly
        protected_fields = ['_id', 'password', 'email', 'createdAt']
        for field in protected_fields:
            update_data.pop(field, None)
        
        # Add update timestamp
        update_data['updatedAt'] = datetime.utcnow()
        
        try:
            result = self.collection.find_one_and_update(
                {'_id': ObjectId(user_id)},
                {'$set': update_data},
                return_document=True
            )
            if result:
                return self._serialize_user(result, include_password=False)
            return None
        except Exception:
            return None
    
    def update_password(self, user_id, new_password):
        """
        Update a user's password
        
        Args:
            user_id (str): User ID
            new_password (str): New plain text password
        
        Returns:
            bool: True if successful
        """
        hashed_password = generate_password_hash(new_password)
        try:
            result = self.collection.update_one(
                {'_id': ObjectId(user_id)},
                {
                    '$set': {
                        'password': hashed_password,
                        'updatedAt': datetime.utcnow()
                    }
                }
            )
            return result.modified_count > 0
        except Exception:
            return False
    
    def delete(self, user_id):
        """
        Delete a user (soft delete - sets isActive to False)
        
        Args:
            user_id (str): User ID
        
        Returns:
            bool: True if successful
        """
        try:
            result = self.collection.update_one(
                {'_id': ObjectId(user_id)},
                {
                    '$set': {
                        'isActive': False,
                        'updatedAt': datetime.utcnow()
                    }
                }
            )
            return result.modified_count > 0
        except Exception:
            return False
    
    def email_exists(self, email):
        """
        Check if an email already exists
        
        Args:
            email (str): Email to check
        
        Returns:
            bool: True if email exists
        """
        return self.collection.find_one({'email': email.lower().strip()}) is not None
    
    def phone_exists(self, phone):
        """
        Check if a phone number already exists
        
        Args:
            phone (str): Phone number to check
        
        Returns:
            bool: True if phone exists
        """
        normalized_phone = ''.join(filter(str.isdigit, phone))
        return self.collection.find_one({'phone': {'$regex': normalized_phone}}) is not None
    
    def get_public_profile(self, user_id):
        """
        Get public profile data (for pilots)
        
        Args:
            user_id (str): User ID
        
        Returns:
            dict or None: Public profile data
        """
        try:
            user = self.collection.find_one({'_id': ObjectId(user_id)})
            if not user:
                return None
            
            # Return only public fields
            public_fields = {
                '_id': str(user['_id']),
                'name': user['name'],
                'userType': user['userType'],
                'location': user.get('location', ''),
                'avatar': user.get('avatar'),
                'isVerified': user.get('isVerified', False)
            }
            
            # Add pilot-specific public fields
            if user['userType'] == self.TYPE_PILOT:
                public_fields.update({
                    'experience': user.get('experience', ''),
                    'droneTypes': user.get('droneTypes', []),
                    'certifications': user.get('certifications', []),
                    'portfolio': user.get('portfolio', []),
                    'skills': user.get('skills', []),
                    'hourlyRate': user.get('hourlyRate'),
                    'availability': user.get('availability', 'available'),
                    'rating': user.get('rating', 0),
                    'totalReviews': user.get('totalReviews', 0),
                    'completedJobs': user.get('completedJobs', 0),
                    'bio': user.get('bio', '')
                })
            
            # Add client-specific public fields
            elif user['userType'] == self.TYPE_CLIENT:
                public_fields.update({
                    'companyName': user.get('companyName', ''),
                    'industry': user.get('industry', ''),
                    'jobsPosted': user.get('jobsPosted', 0)
                })
            
            return public_fields
        except Exception:
            return None
    
    @staticmethod
    def _parse_comma_separated(value):
        """Parse comma-separated string into list"""
        if not value:
            return []
        return [item.strip() for item in value.split(',') if item.strip()]
    
    @staticmethod
    def _serialize_user(user, include_password=False):
        """
        Serialize user document for JSON response
        
        Args:
            user (dict): User document
            include_password (bool): Whether to include password hash
        
        Returns:
            dict: Serialized user data
        """
        if not user:
            return None
        
        serialized = {**user}
        serialized['_id'] = str(user['_id'])
        
        # Convert datetime objects to ISO strings
        if 'createdAt' in serialized and serialized['createdAt']:
            serialized['createdAt'] = serialized['createdAt'].isoformat()
        if 'updatedAt' in serialized and serialized['updatedAt']:
            serialized['updatedAt'] = serialized['updatedAt'].isoformat()
        
        # Remove password by default
        if not include_password:
            serialized.pop('password', None)
        
        return serialized
from django.shortcuts import redirect
import cv2
import numpy as np
from insightface.app import FaceAnalysis
from sklearn.metrics.pairwise import cosine_similarity
from userauth.models import CustomUser
import os

def role_based_redirect(user):
    role = getattr(user, 'role', None)

    if user.is_superuser or role == 'super_admin':
        return redirect('home')
    elif role == 'parish_pastor':
        return redirect('parish-pastor')
    elif role == 'department_head':
        return redirect('department-head')
    elif role == 'ushering_head_admin':
        return redirect('ushering-head-admin')
    elif role == 'usher_admin':
        return redirect('usher-admin')
    elif role == 'member':
        return redirect('member')
    else:
        return redirect('login')   # fallback

# Initialize InsightFace once
_face_app = None
def get_face_app():
    global _face_app
    if _face_app is None:
        _face_app = FaceAnalysis(name="buffalo_s")
        _face_app.prepare(ctx_id=0)
    return _face_app

def get_face_embedding(image_input):
    """
    Extract a face embedding vector from either:
      - a file path (string)
      - a Django InMemoryUploadedFile or TemporaryUploadedFile
    Returns a list of floats or None if no face is detected.
    """
    face_app = get_face_app()

    # 🩵 Case 1: if input is an uploaded file object
    if hasattr(image_input, "read"):
        try:
            file_bytes = np.asarray(bytearray(image_input.read()), dtype=np.uint8)
            img = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
        except Exception as e:
            print(f"Error reading uploaded image: {e}")
            return None

    # 🩵 Case 2: if input is a file path
    elif isinstance(image_input, (str, bytes, os.PathLike)):
        if not os.path.exists(image_input):
            return None
        img = cv2.imread(image_input)

    else:
        # Invalid input type
        print(f"Unsupported input type: {type(image_input)}")
        return None

    # Run detection
    faces = face_app.get(img)
    if len(faces) == 0:
        return None

    # Return first detected embedding
    embedding = faces[0].embedding
    return embedding.tolist()

def is_duplicate_face(new_embedding, threshold: float = 0.6, exclude_user_id=None):
    """
    Compare a new embedding to existing users to check for duplicates.
    Returns True if a similar face already exists (excluding the given user ID if provided).
    """
    if new_embedding is None or not isinstance(new_embedding, (list, np.ndarray)):
        return False  # Invalid input embedding

    new_emb = np.array(new_embedding, dtype=np.float32).reshape(1, -1)

    # Exclude current user if specified
    existing_users = CustomUser.objects.exclude(user_face_embedding=None)
    if exclude_user_id is not None:
        existing_users = existing_users.exclude(id=exclude_user_id)

    if not existing_users.exists():
        return False

    for user in existing_users:
        emb = user.user_face_embedding
        if emb is None or not isinstance(emb, (list, tuple)):
            continue

        try:
            existing_emb = np.array(emb, dtype=np.float32).reshape(1, -1)
            similarity = cosine_similarity(new_emb, existing_emb)[0][0]
        except Exception as e:
            print(f"[WARN] Skipping invalid embedding for user {user.id}: {e}")
            continue

        if similarity >= (1 - threshold):
            print(f"[DUPLICATE DETECTED] User {user.username} matched with similarity {similarity:.4f}")
            return True

    return False
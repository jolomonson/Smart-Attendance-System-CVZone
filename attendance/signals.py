import os
import cv2
import numpy as np
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django.conf import settings
from insightface.app import FaceAnalysis
from .models import FaceEmbedding
from userauth.models import CustomUser

@receiver(post_save, sender=CustomUser)
def update_user_face_embedding(sender, instance, **kwargs):
    """
    Automatically update face embedding when a user's image changes.
    """
    image_field = instance.captured_image or instance.face_image
    if not image_field:
        return

    photo_path = os.path.join(settings.MEDIA_ROOT, image_field.name)
    if not os.path.exists(photo_path):
        print(f"⚠️ Image not found for {instance.email}")
        return

    print(f"🧠 Updating embedding for {instance.email}...")

    # Initialize face model
    app = FaceAnalysis(name='buffalo_s', providers=['CPUExecutionProvider'], allowed_modules=['detection', 'recognition'])
    app.prepare(ctx_id=0, det_size=(640, 640))

    image = cv2.imread(photo_path)
    if image is None:
        print(f"⚠️ Could not read image for {instance.email}")
        return

    faces = app.get(image)
    if not faces:
        print(f"⚠️ No face detected for {instance.email}")
        return

    embedding = faces[0].embedding.tolist()

    FaceEmbedding.objects.update_or_create(
        user=instance,
        defaults={"embedding": embedding, "updated_at": timezone.now()},
    )

    print(f"✅ Embedding updated for {instance.email}")

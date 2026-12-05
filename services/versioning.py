import os
import uuid
import hashlib
import shutil
from PIL import Image, ImageOps
from flask import current_app
from models import db, DocumentVersion


MAGIC_NUMBERS = {
    'pdf': [b'%PDF-'],
    'png': [b'\x89PNG\r\n\x1a\n'],
    'jpg': [b'\xff\xd8\xff'],
    'jpeg': [b'\xff\xd8\xff'],
    'docx': [b'PK\x03\x04'],
    'xlsx': [b'PK\x03\x04'],
    'vsdx': [b'PK\x03\x04'],
}

TEXT_EXTENSIONS = {'txt', 'cfg', 'conf', 'yaml', 'yml', 'json', 'log', 'ini'}


def allowed_file(filename):
    """Check if file has an allowed extension."""
    if not filename or '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    return ext in current_app.config['ALLOWED_EXTENSIONS']


def validate_magic_bytes(file_storage, filename):
    """Validate file content against expected magic bytes / binary signatures."""
    if not filename or '.' not in filename:
        return False

    ext = filename.rsplit('.', 1)[1].lower()
    header = file_storage.read(32)
    file_storage.seek(0)  # Reset pointer

    # 1. Check known binary signatures
    if ext in MAGIC_NUMBERS:
        signatures = MAGIC_NUMBERS[ext]
        return any(header.startswith(sig) for sig in signatures)

    # 2. Check text files: should not contain null bytes (\x00) and be decodable
    if ext in TEXT_EXTENSIONS:
        if b'\x00' in header:
            return False
        return True

    return True


def compute_sha256(file_path):
    """Compute SHA-256 hash of a file on disk."""
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            sha256.update(chunk)
    return sha256.hexdigest()


def save_new_version(document, file_storage, change_note, user):
    """Save a new version of a document with UUID public_id."""
    upload_folder = current_app.config['UPLOAD_FOLDER']
    os.makedirs(upload_folder, exist_ok=True)

    original_filename = file_storage.filename
    ext = original_filename.rsplit('.', 1)[1].lower() if '.' in original_filename else ''
    uuid_filename = f'{uuid.uuid4().hex}.{ext}' if ext else uuid.uuid4().hex
    file_path = os.path.join(upload_folder, uuid_filename)

    # Save to disk
    file_storage.save(file_path)

    file_size = os.path.getsize(file_path)
    sha256 = compute_sha256(file_path)

    # Determine next version number
    latest = document.versions.order_by(DocumentVersion.version_number.desc()).first()
    version_number = (latest.version_number + 1) if latest else 1

    version = DocumentVersion(
        public_id=uuid.uuid4().hex,
        document_id=document.id,
        version_number=version_number,
        file_path=uuid_filename,
        original_filename=original_filename,
        file_size=file_size,
        sha256=sha256,
        change_note=change_note or '',
        uploaded_by=user.id,
    )
    db.session.add(version)
    db.session.flush()

    document.current_version_id = version.id
    db.session.commit()

    try:
        from app.ai.ingestion.triggers import enqueue_ingestion_job_safe
        enqueue_ingestion_job_safe(document, version, force_requeue=True)
    except Exception:
        pass

    return version


def rollback_to_version(document, target_version, user):
    """Rollback a document by creating a new version with the content of target_version."""
    upload_folder = current_app.config['UPLOAD_FOLDER']
    source_path = os.path.join(upload_folder, target_version.file_path)

    ext = target_version.original_filename.rsplit('.', 1)[1].lower() \
        if '.' in target_version.original_filename else ''
    uuid_filename = f'{uuid.uuid4().hex}.{ext}' if ext else uuid.uuid4().hex
    dest_path = os.path.join(upload_folder, uuid_filename)

    shutil.copy2(source_path, dest_path)

    file_size = os.path.getsize(dest_path)
    sha256 = compute_sha256(dest_path)

    latest = document.versions.order_by(DocumentVersion.version_number.desc()).first()
    version_number = (latest.version_number + 1) if latest else 1

    change_note = f'Rollback ke v{target_version.version_number}'

    version = DocumentVersion(
        public_id=uuid.uuid4().hex,
        document_id=document.id,
        version_number=version_number,
        file_path=uuid_filename,
        original_filename=target_version.original_filename,
        file_size=file_size,
        sha256=sha256,
        change_note=change_note,
        uploaded_by=user.id,
    )
    db.session.add(version)
    db.session.flush()

    document.current_version_id = version.id
    db.session.commit()

    try:
        from app.ai.ingestion.triggers import enqueue_ingestion_job_safe
        enqueue_ingestion_job_safe(document, version, force_requeue=True)
    except Exception:
        pass

    return version


def process_avatar(file_storage, user):
    """Process, crop, resize to 256x256, and strip EXIF for user avatar."""
    avatar_folder = current_app.config['AVATAR_FOLDER']
    os.makedirs(avatar_folder, exist_ok=True)

    # Open image with Pillow
    img = Image.open(file_storage)

    # Strip EXIF metadata by creating a new image
    img_format = img.format if img.format in ('PNG', 'JPEG', 'WEBP') else 'PNG'
    
    # Auto-orient based on EXIF before stripping
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass

    # Convert mode to RGB/RGBA
    if img.mode not in ('RGB', 'RGBA'):
        img = img.convert('RGBA' if 'transparency' in img.info else 'RGB')

    # Square crop center
    width, height = img.size
    min_dim = min(width, height)
    left = (width - min_dim) // 2
    top = (height - min_dim) // 2
    right = left + min_dim
    bottom = top + min_dim
    img_cropped = img.crop((left, top, right, bottom))

    # Resize to 256x256
    img_resized = img_cropped.resize((256, 256), Image.Resampling.LANCZOS)

    # Generate filename
    ext = 'webp'
    avatar_filename = f'{user.public_id}_{uuid.uuid4().hex[:8]}.{ext}'
    save_path = os.path.join(avatar_folder, avatar_filename)

    # Save without EXIF
    img_resized.save(save_path, 'WEBP', quality=90)

    # Remove old avatar if exists
    if user.avatar_path:
        old_path = os.path.join(avatar_folder, user.avatar_path)
        if os.path.exists(old_path):
            try:
                os.remove(old_path)
            except Exception:
                pass

    user.avatar_path = avatar_filename
    db.session.commit()

    return avatar_filename

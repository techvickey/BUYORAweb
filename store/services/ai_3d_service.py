"""
Real AI Image-to-3D Model Generation Service (GLB output).

Supports server-side integration with real Image-to-3D APIs via environment variables:
  1. Meshy AI     (MESHY_API_KEY)     - Single & Multi-Image-to-3D (up to 4 angles) -> GLB
  2. Tripo3D AI   (TRIPO3D_API_KEY)   - Single & Multiview Image-to-3D -> GLB
  3. Stability AI (STABILITY_API_KEY) - Stable Fast 3D -> Synchronous GLB

API keys are read strictly from Django settings / os.environ on the backend and
are never exposed to templates, JSON responses, or logs.
"""
import base64
import io
import ipaddress
import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from PIL import Image
from django.conf import settings
from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024        # 10 MB per input product image
MAX_GLB_BYTES = 60 * 1024 * 1024          # 60 MB max GLB file size
MAX_UPLOAD_IMAGES = 6
ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'WEBP'}

# Strict HTTPS hostname suffixes allowed when downloading provider-generated GLB binaries (SSRF protection)
ALLOWED_GLB_HOST_SUFFIXES = (
    'meshy.ai',
    'tripo3d.ai',
    'tripo3d.com',
    'stability.ai',
    'cloudfront.net',
    'amazonaws.com',
    'r2.cloudflarestorage.com',
    'storage.googleapis.com',
)


class AI3DServiceError(Exception):
    """Raised when an AI 3D provider call or validation fails."""


def get_configured_provider():
    """
    Determine which real Image-to-3D provider is configured in server-side env vars.
    Returns tuple (provider_name, api_key) or (None, None).
    """
    preferred = getattr(settings, 'AI_3D_PROVIDER', '').strip().lower()
    providers = {
        'meshy': getattr(settings, 'MESHY_API_KEY', '').strip(),
        'tripo': getattr(settings, 'TRIPO3D_API_KEY', '').strip(),
        'tripo3d': getattr(settings, 'TRIPO3D_API_KEY', '').strip(),
        'stability': getattr(settings, 'STABILITY_API_KEY', '').strip(),
    }

    if preferred in providers and providers[preferred]:
        normalized = 'tripo' if preferred == 'tripo3d' else preferred
        return normalized, providers[preferred]

    # Auto-detect first configured key
    for name in ('meshy', 'tripo', 'stability'):
        if providers[name]:
            return name, providers[name]

    return None, None


def get_provider_display_status():
    """Non-sensitive summary of configured AI 3D provider for admin UI status badge."""
    provider, _ = get_configured_provider()
    labels = {
        'meshy': 'Meshy AI (Multi-Image to 3D)',
        'tripo': 'Tripo3D AI (Image to 3D)',
        'stability': 'Stability AI (Stable Fast 3D)',
    }
    return {
        'configured': bool(provider),
        'provider': provider or '',
        'provider_label': labels.get(provider, 'Not Configured'),
    }


def validate_and_prepare_images(uploaded_files):
    """
    Validate uploaded product images strictly using Pillow before sending to any AI API.
    Returns list of dicts: [{'bytes': ..., 'mime': 'image/jpeg', 'ext': 'jpg', 'data_uri': '...'}]
    """
    if not uploaded_files:
        raise AI3DServiceError("Please upload at least 1 product image to generate a 3D model.")

    if len(uploaded_files) > MAX_UPLOAD_IMAGES:
        raise AI3DServiceError(f"Please upload at most {MAX_UPLOAD_IMAGES} product images for 3D generation.")

    prepared = []
    for idx, fobj in enumerate(uploaded_files, start=1):
        if fobj.size > MAX_IMAGE_BYTES:
            raise AI3DServiceError(f"Image #{idx} exceeds the 10 MB size limit.")

        raw = fobj.read()
        if not raw:
            raise AI3DServiceError(f"Image #{idx} is empty.")

        try:
            with Image.open(io.BytesIO(raw)) as im:
                im.verify()
            with Image.open(io.BytesIO(raw)) as im:
                fmt = (im.format or '').upper()
                if fmt not in ALLOWED_IMAGE_FORMATS:
                    raise AI3DServiceError(
                        f"Image #{idx} has unsupported format '{fmt}'. Please upload JPG, PNG, or WEBP."
                    )
                # Normalize & downscale huge images cleanly for reliable API payloads (max 1536px)
                max_side = 1536
                if im.width > max_side or im.height > max_side:
                    im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

                out = io.BytesIO()
                if fmt == 'PNG' and im.mode in ('RGBA', 'LA', 'P'):
                    im.convert('RGBA').save(out, format='PNG', optimize=True)
                    mime = 'image/png'
                    ext = 'png'
                else:
                    im.convert('RGB').save(out, format='JPEG', quality=90, optimize=True)
                    mime = 'image/jpeg'
                    ext = 'jpg'
                clean_bytes = out.getvalue()
        except AI3DServiceError:
            raise
        except Exception:
            raise AI3DServiceError(f"Image #{idx} is not a valid image file. Please upload JPG, PNG, or WEBP.")

        b64 = base64.b64encode(clean_bytes).decode('ascii')
        prepared.append({
            'bytes': clean_bytes,
            'mime': mime,
            'ext': ext,
            'data_uri': f"data:{mime};base64,{b64}",
        })

    return prepared


def validate_glb_bytes(raw_bytes):
    """Verify binary payload is a valid GLB (glTF 2.0 binary container) within size limit."""
    if not raw_bytes:
        raise AI3DServiceError("Downloaded or uploaded GLB file is empty.")
    if len(raw_bytes) > MAX_GLB_BYTES:
        raise AI3DServiceError("GLB model exceeds the maximum allowed file size (60 MB).")
    if len(raw_bytes) < 12 or raw_bytes[:4] != b'glTF':
        raise AI3DServiceError("Invalid GLB file format (missing glTF binary header).")
    return True


def _validate_safe_external_glb_url(url):
    """SSRF-safe validation for provider-returned GLB download URLs."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != 'https':
        raise AI3DServiceError("Blocked non-HTTPS 3D model URL from external provider.")

    hostname = (parsed.hostname or '').strip().lower()
    if not hostname:
        raise AI3DServiceError("Invalid 3D model download URL.")

    if not any(hostname == s or hostname.endswith('.' + s) for s in ALLOWED_GLB_HOST_SUFFIXES):
        raise AI3DServiceError(f"Blocked untrusted 3D model host: {hostname}")

    # Resolve hostname and reject loopback / private / link-local addresses
    try:
        infos = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
        for info in infos:
            ip_str = info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
            ):
                raise AI3DServiceError("Blocked download from restricted network address.")
    except AI3DServiceError:
        raise
    except Exception:
        raise AI3DServiceError("Could not resolve external 3D model storage host.")

    return url


def download_and_save_glb(glb_remote_url, job_instance):
    """Safely download remote GLB binary from verified provider CDN and store in local Media storage."""
    safe_url = _validate_safe_external_glb_url(glb_remote_url)
    req = urllib.request.Request(safe_url, headers={'User-Agent': 'BUYORA-3D-Pipeline/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            chunks = []
            total = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_GLB_BYTES:
                    raise AI3DServiceError("Generated GLB model exceeds 60 MB limit.")
                chunks.append(chunk)
            raw_glb = b''.join(chunks)
    except AI3DServiceError:
        raise
    except Exception as e:
        raise AI3DServiceError(f"Failed to download generated GLB model: {e}")

    validate_glb_bytes(raw_glb)
    filename = f"model_{uuid.uuid4().hex[:14]}.glb"
    job_instance.glb_file.save(filename, ContentFile(raw_glb), save=False)
    job_instance.glb_url = job_instance.glb_file.url
    return job_instance.glb_url


def _http_json(url, method='GET', headers=None, payload=None, timeout=60):
    """Perform HTTPS JSON request using Python stdlib urllib."""
    req_headers = {'User-Agent': 'BUYORA-3D-Pipeline/1.0', 'Accept': 'application/json'}
    if headers:
        req_headers.update(headers)
    body = None
    if payload is not None:
        body = json.dumps(payload).encode('utf-8')
        req_headers['Content-Type'] = 'application/json'

    req = urllib.request.Request(url, data=body, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode('utf-8', errors='replace')
            return json.loads(text) if text.strip() else {}
    except urllib.error.HTTPError as e:
        err_body = ''
        try:
            err_body = e.read().decode('utf-8', errors='replace')[:400]
        except Exception:
            pass
        detail = err_body
        try:
            parsed = json.loads(err_body)
            detail = parsed.get('message') or parsed.get('error') or parsed.get('detail') or err_body
        except Exception:
            pass
        raise AI3DServiceError(f"AI 3D API error (HTTP {e.code}): {detail}")
    except urllib.error.URLError as e:
        raise AI3DServiceError(f"Could not reach AI 3D API: {e.reason}")


def _encode_multipart(fields, files):
    """Build RFC 7578 multipart/form-data body without external dependencies."""
    boundary = f"----BuyoraBoundary{uuid.uuid4().hex}"
    lines = []
    for k, v in (fields or {}).items():
        lines.append(f"--{boundary}\r\n".encode('utf-8'))
        lines.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode('utf-8'))
        lines.append(f"{v}\r\n".encode('utf-8'))
    for field_name, filename, content_type, data in (files or []):
        lines.append(f"--{boundary}\r\n".encode('utf-8'))
        lines.append(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode('utf-8')
        )
        lines.append(f"Content-Type: {content_type}\r\n\r\n".encode('utf-8'))
        lines.append(data)
        lines.append(b"\r\n")
    lines.append(f"--{boundary}--\r\n".encode('utf-8'))
    return b''.join(lines), f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------------------
# Provider 1: Meshy AI (Single Image & Multi-Image to 3D)
# ---------------------------------------------------------------------------
def _meshy_start(api_key, prepared_images):
    headers = {'Authorization': f'Bearer {api_key}'}
    if len(prepared_images) >= 2:
        endpoint = 'multi-image-to-3d'
        url = 'https://api.meshy.ai/openapi/v1/multi-image-to-3d'
        payload = {
            'image_urls': [img['data_uri'] for img in prepared_images[:4]],
            'should_remesh': True,
            'should_texture': True,
        }
    else:
        endpoint = 'image-to-3d'
        url = 'https://api.meshy.ai/openapi/v1/image-to-3d'
        payload = {
            'image_url': prepared_images[0]['data_uri'],
            'should_remesh': True,
            'should_texture': True,
        }

    resp = _http_json(url, method='POST', headers=headers, payload=payload, timeout=90)
    task_id = resp.get('result') or resp.get('id')
    if not task_id:
        raise AI3DServiceError("Meshy AI did not return a valid task ID.")
    return {
        'status': 'processing',
        'progress': 5,
        'external_task_id': str(task_id),
        'external_endpoint': endpoint,
    }


def _meshy_poll(api_key, job):
    endpoint = job.external_endpoint or 'image-to-3d'
    if endpoint not in ('image-to-3d', 'multi-image-to-3d'):
        endpoint = 'image-to-3d'
    url = f"https://api.meshy.ai/openapi/v1/{endpoint}/{urllib.parse.quote(job.external_task_id, safe='')}"
    headers = {'Authorization': f'Bearer {api_key}'}
    data = _http_json(url, method='GET', headers=headers, timeout=45)

    raw_status = str(data.get('status', '')).upper()
    progress = int(data.get('progress') or 0)

    if raw_status == 'SUCCEEDED':
        model_urls = data.get('model_urls') or {}
        glb_remote = model_urls.get('glb')
        if not glb_remote:
            raise AI3DServiceError("Meshy AI succeeded but did not provide a GLB model URL.")
        local_url = download_and_save_glb(glb_remote, job)
        return {'status': 'succeeded', 'progress': 100, 'glb_url': local_url}
    elif raw_status in ('FAILED', 'EXPIRED', 'CANCELED'):
        err = data.get('task_error', {}).get('message') or f"Meshy task ended with status: {raw_status}"
        return {'status': 'failed', 'progress': progress, 'error': err}
    else:
        return {'status': 'processing', 'progress': max(5, min(95, progress))}


# ---------------------------------------------------------------------------
# Provider 2: Tripo3D AI (Single Image & Multiview Image to 3D)
# ---------------------------------------------------------------------------
def _tripo_upload_image(api_key, img_dict, idx):
    body, content_type = _encode_multipart(
        fields={},
        files=[('file', f"product_{idx}.{img_dict['ext']}", img_dict['mime'], img_dict['bytes'])],
    )
    req = urllib.request.Request(
        'https://api.tripo3d.ai/v2/openapi/upload',
        data=body,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': content_type,
            'User-Agent': 'BUYORA-3D-Pipeline/1.0',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            token = (data.get('data') or {}).get('image_token')
            if not token:
                raise AI3DServiceError("Tripo3D image upload did not return an image_token.")
            return token
    except AI3DServiceError:
        raise
    except urllib.error.HTTPError as e:
        err_text = e.read().decode('utf-8', errors='replace')[:300]
        raise AI3DServiceError(f"Tripo3D upload error (HTTP {e.code}): {err_text}")
    except Exception as e:
        raise AI3DServiceError(f"Tripo3D upload failed: {e}")


def _tripo_start(api_key, prepared_images):
    headers = {'Authorization': f'Bearer {api_key}'}
    if len(prepared_images) >= 2:
        tokens = [_tripo_upload_image(api_key, img, idx) for idx, img in enumerate(prepared_images[:4], start=1)]
        file_entries = [{'type': prepared_images[i]['ext'], 'file_token': tok} for i, tok in enumerate(tokens)]
        # Tripo multiview_to_model expects up to 4 view slots (front, left, back, right)
        while len(file_entries) < 4:
            file_entries.append({})
        payload = {
            'type': 'multiview_to_model',
            'files': file_entries[:4],
        }
        endpoint = 'multiview_to_model'
    else:
        token = _tripo_upload_image(api_key, prepared_images[0], 1)
        payload = {
            'type': 'image_to_model',
            'file': {'type': prepared_images[0]['ext'], 'file_token': token},
        }
        endpoint = 'image_to_model'

    resp = _http_json('https://api.tripo3d.ai/v2/openapi/task', method='POST', headers=headers, payload=payload, timeout=60)
    task_id = (resp.get('data') or {}).get('task_id')
    if not task_id:
        raise AI3DServiceError("Tripo3D did not return a valid task_id.")
    return {
        'status': 'processing',
        'progress': 8,
        'external_task_id': str(task_id),
        'external_endpoint': endpoint,
    }


def _tripo_poll(api_key, job):
    url = f"https://api.tripo3d.ai/v2/openapi/task/{urllib.parse.quote(job.external_task_id, safe='')}"
    headers = {'Authorization': f'Bearer {api_key}'}
    resp = _http_json(url, method='GET', headers=headers, timeout=45)
    data = resp.get('data') or {}
    raw_status = str(data.get('status', '')).lower()
    progress = int(data.get('progress') or 0)

    if raw_status == 'success':
        out = data.get('output') or {}
        glb_remote = out.get('pbr_model') or out.get('model') or out.get('base_model')
        if not glb_remote:
            raise AI3DServiceError("Tripo3D finished but did not return a GLB URL.")
        local_url = download_and_save_glb(glb_remote, job)
        return {'status': 'succeeded', 'progress': 100, 'glb_url': local_url}
    elif raw_status in ('failed', 'cancelled', 'unknown'):
        return {'status': 'failed', 'progress': progress, 'error': f"Tripo3D generation failed ({raw_status})."}
    else:
        return {'status': 'processing', 'progress': max(8, min(95, progress))}


# ---------------------------------------------------------------------------
# Provider 3: Stability AI (Stable Fast 3D — Synchronous GLB binary)
# ---------------------------------------------------------------------------
def _stability_generate_sync(api_key, prepared_images, job):
    primary = prepared_images[0]
    body, content_type = _encode_multipart(
        fields={'texture_resolution': '1024', 'foreground_ratio': '0.85'},
        files=[('image', f"product.{primary['ext']}", primary['mime'], primary['bytes'])],
    )
    req = urllib.request.Request(
        'https://api.stability.ai/v2beta/3d/stable-fast-3d',
        data=body,
        headers={
            'Authorization': f'Bearer {api_key}',
            'Accept': 'model/gltf-binary',
            'Content-Type': content_type,
            'User-Agent': 'BUYORA-3D-Pipeline/1.0',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw_glb = resp.read()
    except urllib.error.HTTPError as e:
        err_text = e.read().decode('utf-8', errors='replace')[:350]
        raise AI3DServiceError(f"Stability AI 3D API error (HTTP {e.code}): {err_text}")
    except Exception as e:
        raise AI3DServiceError(f"Stability AI 3D request failed: {e}")

    validate_glb_bytes(raw_glb)
    filename = f"model_{uuid.uuid4().hex[:14]}.glb"
    job.glb_file.save(filename, ContentFile(raw_glb), save=False)
    job.glb_url = job.glb_file.url
    return {
        'status': 'succeeded',
        'progress': 100,
        'external_task_id': f"sf3d-{uuid.uuid4().hex[:10]}",
        'external_endpoint': 'stable-fast-3d',
        'glb_url': job.glb_url,
    }


# ---------------------------------------------------------------------------
# Public Orchestration Entrypoints
# ---------------------------------------------------------------------------
def start_3d_generation_job(job, uploaded_files):
    """
    Validate uploaded product images and initiate a real Image-to-3D GLB generation job
    using the configured backend API provider.
    """
    provider, api_key = get_configured_provider()
    if not provider or not api_key:
        raise AI3DServiceError(
            "No AI Image-to-3D API key is configured on the server. "
            "Please set MESHY_API_KEY, TRIPO3D_API_KEY, or STABILITY_API_KEY in your backend environment variables (.env / Secrets) and restart the server."
        )

    prepared_images = validate_and_prepare_images(uploaded_files)
    job.provider = provider

    if provider == 'meshy':
        result = _meshy_start(api_key, prepared_images)
    elif provider == 'tripo':
        result = _tripo_start(api_key, prepared_images)
    elif provider == 'stability':
        result = _stability_generate_sync(api_key, prepared_images, job)
    else:
        raise AI3DServiceError(f"Unsupported AI 3D provider: {provider}")

    job.external_task_id = result.get('external_task_id', '')
    job.external_endpoint = result.get('external_endpoint', '')
    job.status = result.get('status', 'processing')
    job.progress = result.get('progress', 0)
    if result.get('glb_url'):
        job.glb_url = result['glb_url']
    job.error_message = ''
    job.save()
    return job


def poll_3d_generation_job(job):
    """Poll the external AI provider for an in-progress Product3DJob and download GLB upon completion."""
    if job.status in ('succeeded', 'failed'):
        return job

    provider = (job.provider or '').strip().lower()
    _, api_key = get_configured_provider()
    if provider == 'meshy':
        api_key = getattr(settings, 'MESHY_API_KEY', '').strip()
    elif provider == 'tripo':
        api_key = getattr(settings, 'TRIPO3D_API_KEY', '').strip()
    elif provider == 'stability':
        api_key = getattr(settings, 'STABILITY_API_KEY', '').strip()

    if not api_key:
        job.status = 'failed'
        job.error_message = 'Server API key for this 3D provider is no longer configured.'
        job.save()
        return job

    try:
        if provider == 'meshy':
            res = _meshy_poll(api_key, job)
        elif provider == 'tripo':
            res = _tripo_poll(api_key, job)
        else:
            res = {'status': 'failed', 'progress': job.progress, 'error': 'Unsupported provider for polling.'}

        job.status = res.get('status', job.status)
        job.progress = int(res.get('progress', job.progress))
        if res.get('glb_url'):
            job.glb_url = res['glb_url']
        if res.get('error'):
            job.error_message = str(res['error'])
        job.save()
    except AI3DServiceError as e:
        job.status = 'failed'
        job.error_message = str(e)
        job.save()
    except Exception as e:
        logger.exception("Unexpected error polling AI 3D job %s", job.job_id)
        job.status = 'failed'
        job.error_message = f"Unexpected polling error: {e}"
        job.save()

    return job

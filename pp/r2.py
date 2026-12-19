"""Upload to Cloudflare R2 (S3 API). Needs env: R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET."""
import os, mimetypes

def client():
    import boto3
    return boto3.client("s3", endpoint_url=f"https://{os.environ['R2_ACCOUNT_ID'].strip()}.r2.cloudflarestorage.com",
                        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"].strip(),
                        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"].strip(), region_name="auto")

def enabled():
    return all(os.environ.get(k) for k in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"))

def upload(path, key):
    ct = {".m4a": "audio/mp4", ".json": "application/json"}.get(os.path.splitext(path)[1]) or mimetypes.guess_type(path)[0] or "application/octet-stream"
    client().upload_file(path, os.environ["R2_BUCKET"], key, ExtraArgs={"ContentType": ct, "CacheControl": "private, max-age=3600"})

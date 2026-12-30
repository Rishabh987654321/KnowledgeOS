"""Create the local development and test buckets. Hosted buckets are set up by hand (phase 10)."""

import asyncio
from urllib.parse import urlsplit

from botocore.exceptions import ClientError
from knowledgeos_common.storage import StorageSettings, s3_client

BUCKETS = {
    # bucket: the web origin allowed to upload to it from a browser
    "knowledgeos-documents": "http://localhost:3000",
    "knowledgeos-test": "http://localhost:3100",
}


async def main() -> None:
    settings = StorageSettings()
    if urlsplit(settings.s3_endpoint_url).hostname not in ("localhost", "127.0.0.1"):
        raise SystemExit("S3_ENDPOINT_URL is not local, so buckets are left alone")
    async with s3_client(settings) as client:
        for bucket, origin in BUCKETS.items():
            for attempt in range(20):
                try:
                    await client.create_bucket(Bucket=bucket)
                except ClientError as exc:
                    code = exc.response["Error"]["Code"]
                    if code in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                        break
                    if attempt == 19:
                        raise
                    await asyncio.sleep(0.5)
                else:
                    break
            await client.put_bucket_cors(
                Bucket=bucket,
                CORSConfiguration={
                    "CORSRules": [
                        {
                            "AllowedOrigins": [origin],
                            "AllowedMethods": ["PUT"],
                            "AllowedHeaders": ["content-type"],
                            "MaxAgeSeconds": 600,
                        }
                    ]
                },
            )


asyncio.run(main())

"""AWS utility functions for authentication and session management."""
import boto3
from typing import Optional
from .config import config
import os

def get_assumed_role_session(
    role_arn: Optional[str] = None,
    session_name: str = "KBComparisonSession"
) -> boto3.Session:
    """Get a boto3 session with assumed role credentials.
    
    Args:
        role_arn: ARN of the role to assume. If None, uses AWS_ROLE_ARN from config
        session_name: Name for the assumed role session
        
    Returns:
        boto3.Session with assumed role credentials
    """
    role_arn = role_arn or os.getenv("AWS_ROLE_ARN")
    if not role_arn:
        raise ValueError("AWS_ROLE_ARN environment variable not set")
    
    sts = boto3.client("sts")
    assumed_role = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName=session_name
    )
    
    credentials = assumed_role["Credentials"]
    return boto3.Session(
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
        region_name=config.aws.region
    ) 
"""Configuration settings for the knowledge base comparison project."""
from pathlib import Path
from typing import Optional
from pydantic import BaseModel
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class AWSConfig(BaseModel):
    """AWS configuration settings."""
    region: str = os.getenv("AWS_REGION", "us-east-1")
    kendra_index_id: Optional[str] = os.getenv("AWS_KENDRA_INDEX_ID")
    bedrock_kb_id: Optional[str] = os.getenv("AWS_BEDROCK_KB_ID")
    bedrock_model_id: str = os.getenv("AWS_BEDROCK_MODEL_ID", "anthropic.claude-v2")

class ProjectConfig(BaseModel):
    """Project-wide configuration settings."""
    aws: AWSConfig = AWSConfig()
    data_dir: Path = Path(__file__).parent.parent / "data"
    results_dir: Path = Path(__file__).parent.parent / "results"
    
    def ensure_directories(self):
        """Ensure all required directories exist."""
        self.data_dir.mkdir(exist_ok=True)
        self.results_dir.mkdir(exist_ok=True)

# Create global config instance
config = ProjectConfig()
config.ensure_directories() 
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Optional
import uuid
import asyncio
import os
from dotenv import load_dotenv
import aiohttp

load_dotenv()

PIXAZO_API_KEY = os.getenv("PIXAZO_API_KEY")
if not PIXAZO_API_KEY:
    raise ValueError("Missing PIXAZO_API_KEY in .env file")

# Free Pixazo endpoint (Studio Ghibli – image-to-image)
PIXAZO_API_URL = "https://gateway.pixazo.ai/studio-ghibli/v1/studio-ghibli/generate"

app = FastAPI(title="AI Art Agent - Pixazo Free API")

jobs = {}

class TransformRequest(BaseModel):
    image_url: str   # base64 data URL
    style: str

class JobResponse(BaseModel):
    job_id: str
    status: str

class StatusResponse(BaseModel):
    job_id: str
    status: str
    result_url: Optional[str] = None
    error: Optional[str] = None

def get_prompt_for_style(style: str) -> str:
    prompts = {
        "anime": "anime style, studio ghibli, vibrant colors, sharp lines, high quality, masterpiece",
        "cartoon": "cartoon style, pixar animation, colorful, smooth shading, playful",
        "manga": "manga style, black ink outlines, screentone shading, japanese manga aesthetic",
        "watercolor": "watercolor painting, soft wet brush textures, artistic splashes, delicate",
        "digital_art": "digital art, concept art, crisp rendering, fantasy art, professional"
    }
    return prompts.get(style, prompts["anime"])

async def call_pixazo(image_base64: str, style: str) -> str:
    """Call Pixazo's free Studio Ghibli API and return output image URL."""
    prompt = get_prompt_for_style(style)
    negative_prompt = "blurry, ugly, deformed, lowres, watermark, text"
    
    headers = {
        "Ocp-Apim-Subscription-Key": PIXAZO_API_KEY,
        "Content-Type": "application/json"
    }
    payload = {
        "prompt": prompt,
        "negative_prompt": negative_prompt,
        "image": image_base64,   # expects full data URL: data:image/...;base64,...
        "strength": 0.75,
        "num_inference_steps": 30,
        "guidance_scale": 7.5
    }
    
    async with aiohttp.ClientSession() as session:
        # 1. Submit the generation job
        async with session.post(PIXAZO_API_URL, json=payload, headers=headers) as resp:
            if resp.status != 200:
                error_text = await resp.text()
                raise Exception(f"Pixazo API error ({resp.status}): {error_text}")
            data = await resp.json()
            
        polling_url = data.get("polling_url")
        if not polling_url:
            raise Exception("No polling URL in response")
        
        # 2. Poll until completion (max 60 attempts, 2 sec each)
        for _ in range(60):
            await asyncio.sleep(2)
            async with session.get(polling_url, headers=headers) as poll_resp:
                if poll_resp.status != 200:
                    continue
                poll_data = await poll_resp.json()
                if poll_data.get("status") == "COMPLETED":
                    result = poll_data.get("output", {})
                    image_url = result.get("image_url") or result.get("url")
                    if not image_url:
                        raise Exception("No image URL in completed response")
                    return image_url
                elif poll_data.get("status") == "FAILED":
                    error_msg = poll_data.get("error", "Generation failed")
                    raise Exception(f"Pixazo generation failed: {error_msg}")
        raise Exception("Timeout waiting for image generation (over 2 minutes)")

async def process_job(job_id: str, image_url: str, style: str):
    jobs[job_id]["status"] = "processing"
    try:
        result_url = await call_pixazo(image_url, style)
        jobs[job_id]["status"] = "completed"
        jobs[job_id]["result_url"] = result_url
    except Exception as e:
        jobs[job_id]["status"] = "failed"
        jobs[job_id]["error"] = str(e)

@app.post("/transform", response_model=JobResponse)
async def start_transform(req: TransformRequest):
    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "pending", "result_url": None, "error": None}
    asyncio.create_task(process_job(job_id, req.image_url, req.style))
    return JobResponse(job_id=job_id, status="pending")

@app.get("/status/{job_id}", response_model=StatusResponse)
async def get_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return StatusResponse(
        job_id=job_id,
        status=job["status"],
        result_url=job.get("result_url"),
        error=job.get("error")
    )

@app.get("/health")
async def health():
    return {"status": "alive", "pixazo_configured": bool(PIXAZO_API_KEY)}

@app.get("/test-pixazo")
async def test_pixazo():
    """Test with a tiny 1x1 pixel base64 image."""
    test_base64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    try:
        result = await call_pixazo(test_base64, "anime")
        return {"success": True, "output_image": result}
    except Exception as e:
        return {"success": False, "error": str(e)}
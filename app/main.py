
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.services.player_predictions import generate_player_predictions


app = FastAPI(
    title="FPL AI Agent API",
    description="Backend API for FPL player predictions and decision-making.",
    version="1.0.0",
)


# Allow the Lovable frontend to communicate with our backend.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "FPL AI Agent API is running!",
        "status": "online",
        "version": "1.0.0",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "FPL AI Agent",
    }


@app.get("/api/predictions")
def get_predictions():
    try:
        predictions = generate_player_predictions()

        return {
            "success": True,
            "count": len(predictions),
            "predictions": predictions,
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate predictions: {str(error)}",
        )


@app.get("/api/predictions/top")
def get_top_predictions(limit: int = 20):
    if limit < 1 or limit > 100:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 100.",
        )

    try:
        predictions = generate_player_predictions()

        return {
            "success": True,
            "count": min(limit, len(predictions)),
            "predictions": predictions[:limit],
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not generate predictions: {str(error)}",
        )

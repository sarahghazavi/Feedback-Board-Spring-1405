import os
import secrets

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Response, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import Base, engine, get_db
from app.auth import create_session, load_admin_settings, require_admin

load_dotenv()

admin_settings = load_admin_settings()
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Feedback Board API",
    description="A simple feedback board API built with FastAPI and SQLAlchemy.",
    version="1.0.0",
)

frontend_origin = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin, "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/auth/login", response_model=schemas.LoginResponse)
def login(login_data: schemas.LoginRequest, db: Session = Depends(get_db)):
    is_valid_username = secrets.compare_digest(login_data.username.encode("utf-8"), admin_settings.username.encode("utf-8"))
    is_valid_password = secrets.compare_digest(login_data.password.encode("utf-8"), admin_settings.password.encode("utf-8"))

    if not is_valid_username or not is_valid_password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    return {
        "access_token": create_session(db, admin_settings),
        "expires_in": admin_settings.session_ttl,
        "token_type": "bearer",
    }


@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(session: models.AdminSession = Depends(require_admin), db: Session = Depends(get_db)):
    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/feedback",
    response_model=schemas.FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_feedback(
    feedback_data: schemas.FeedbackCreate,
    db: Session = Depends(get_db),
):
    return crud.create_feedback(db=db, feedback_data=feedback_data)


@app.get("/feedback", response_model=list[schemas.FeedbackResponse])
def list_feedbacks(
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin),
):
    return crud.get_feedbacks(db=db)


@app.patch("/feedback/{feedback_id}/status", response_model=schemas.FeedbackResponse)
def change_feedback_status(
    feedback_id: int,
    status_data: schemas.FeedbackStatusUpdate,
    db: Session = Depends(get_db),
    _: bool = Depends(require_admin),
):
    feedback = crud.get_feedback_by_id(db=db, feedback_id=feedback_id)

    if feedback is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Feedback not found.",
        )

    return crud.update_feedback_status(
        db=db,
        feedback=feedback,
        status=status_data.status,
    )
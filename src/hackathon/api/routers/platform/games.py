"""Space-themed quiz games for participants."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from ...core.deps import CurrentUser, DbConnection
from ...models.domain import (
    award_points,
)

router = APIRouter()


class SpaceQuizRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    quizId: Literal["rospin-sat-1", "orbita-leo", "legea-78"]
    answer: str = Field(min_length=1, max_length=120)


SPACE_QUIZ_ANSWERS: dict[str, dict[str, Any]] = {
    "rospin-sat-1": {
        "question": "Care este numele primului nanosatelit educațional dezvoltat de ROSPIN?",
        "expected": "rospin-sat-1",
        "points": 10,
    },
    "orbita-leo": {
        "question": "Ce înseamnă acronimul LEO în domeniul spațial?",
        "expected": "low earth orbit",
        "points": 10,
    },
    "legea-78": {
        "question": "Ce lege reglementează activitatea de voluntariat în România? (număr/an)",
        "expected": "78/2014",
        "points": 10,
    },
}


@router.get("/games/space-quiz", summary="List available space educational quizzes")
def list_space_quizzes(_user: CurrentUser) -> list[dict[str, Any]]:
    return [
        {"quizId": qid, "question": q["question"], "points": q["points"]}
        for qid, q in SPACE_QUIZ_ANSWERS.items()
    ]


@router.post("/games/space-quiz", summary="Submit space quiz answer for verified points")
def submit_space_quiz(
    payload: SpaceQuizRequest,
    user: CurrentUser,
    db: DbConnection,
) -> dict[str, Any]:
    quiz = SPACE_QUIZ_ANSWERS[payload.quizId]
    is_correct = payload.answer.strip().lower() == quiz["expected"]
    if not is_correct:
        return {
            "correct": False,
            "pointsAwarded": False,
            "message": "Răspuns incorect. Mai încearcă!",
        }

    tx, created = award_points(
        db,
        user_id=int(user["id"]),
        points=int(quiz["points"]),
        reason="game.quiz_solved",
        source="games",
        source_id=payload.quizId,
        actor_id=int(user["id"]),
    )
    return {
        "correct": True,
        "pointsAwarded": created,
        "transaction": tx,
    }

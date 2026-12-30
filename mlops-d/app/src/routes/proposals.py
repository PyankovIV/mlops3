
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from ..auth import get_current_user
from ..tools.ticket_tools import confirm_ticket_proposal


logger = logging.getLogger(__name__)

router = APIRouter(tags=["Proposals"])


@router.post("/proposals/{proposal_id}/confirm")
async def confirm_proposal(
    proposal_id: UUID,
    user: dict = Depends(get_current_user),
):
    try:
        result = await confirm_ticket_proposal(
            user=user,
            proposal_id=str(proposal_id),
        )

    except Exception:
        logger.exception(
            "Failed to confirm proposal %s",
            proposal_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Unable to submit ticket to Domain API",
        )

    error = result.get("error")

    if error == "proposal_not_found":
        raise HTTPException(
            status_code=404,
            detail="Proposal not found",
        )

    if error == "proposal_expired":
        raise HTTPException(
            status_code=410,
            detail="Proposal has expired",
        )

    if error in {
        "proposal_not_pending",
        "payload_hash_mismatch",
    }:
        raise HTTPException(
            status_code=409,
            detail=result,
        )

    if error:
        raise HTTPException(
            status_code=400,
            detail=result,
        )

    return result

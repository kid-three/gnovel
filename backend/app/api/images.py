"""Storyboard studio: panel image versions. Rendering is queued for the worker."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import OpenRouterDep, SessionDep, SettingsDep, get_or_404
from app.jobs.queue import JobQueue, get_queue
from app.models import Chapter, ImageVersion, Panel, Project, Scene
from app.schemas.images import (
    ApprovedImage,
    ApproveResult,
    EditImage,
    GenerateImage,
    ImagePrompt,
    ImageVersionRead,
)
from app.services import storyboard
from app.services.openrouter import OpenRouterClient, OpenRouterError, OpenRouterNotConfigured

router = APIRouter(prefix="/api", tags=["images"])

QueueDep = Annotated[JobQueue, Depends(get_queue)]


async def _require_image_model(session: SessionDep, openrouter: OpenRouterClient) -> None:
    if not await openrouter.configured_for(session, "image"):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Images need OPENROUTER_API_KEY and an image model (OPENROUTER_MODEL_IMAGE)",
        )


@router.get("/panels/{panel_id}/images", response_model=list[ImageVersionRead])
async def list_images(panel_id: int, session: SessionDep) -> list[ImageVersion]:
    await get_or_404(session, Panel, panel_id)
    result = await session.scalars(
        select(ImageVersion)
        .where(ImageVersion.panel_id == panel_id)
        .order_by(ImageVersion.version.desc())
    )
    return list(result)


@router.get("/projects/{project_id}/approved-images", response_model=list[ApprovedImage])
async def approved_images(project_id: int, session: SessionDep) -> list[ApprovedImage]:
    await get_or_404(session, Project, project_id)
    rows = await session.execute(
        select(ImageVersion.panel_id, ImageVersion.id, ImageVersion.image_path)
        .join(Panel, Panel.id == ImageVersion.panel_id)
        .join(Scene, Scene.id == Panel.scene_id)
        .join(Chapter, Chapter.id == Scene.chapter_id)
        .where(Chapter.project_id == project_id, ImageVersion.is_approved)
    )
    return [
        ApprovedImage(panel_id=panel_id, version_id=vid, image_url=f"/media/{path}")
        for panel_id, vid, path in rows
    ]


@router.post("/panels/{panel_id}/image-prompt", response_model=ImagePrompt)
async def draft_prompt(
    panel_id: int, session: SessionDep, openrouter: OpenRouterDep
) -> ImagePrompt:
    """Let the utility model write a prompt the author can edit before generating."""
    await get_or_404(session, Panel, panel_id)
    try:
        prompt = await storyboard.write_image_prompt(session, openrouter, panel_id)
    except OpenRouterNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except OpenRouterError as exc:
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await session.commit()
    return ImagePrompt(prompt=prompt)


@router.post(
    "/panels/{panel_id}/images",
    response_model=ImageVersionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_image(
    panel_id: int,
    data: GenerateImage,
    session: SessionDep,
    queue: QueueDep,
    openrouter: OpenRouterDep,
) -> ImageVersion:
    panel = await get_or_404(session, Panel, panel_id)
    await _require_image_model(session, openrouter)
    source_id = None
    if data.reference == "previous_panel":
        reference = await storyboard.previous_approved(session, panel)
        if reference is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "No earlier panel has an approved image to use"
            )
        source_id = reference.id
    version = await storyboard.create_version(
        session,
        panel_id,
        kind="continue" if source_id else "new",
        prompt=data.prompt.strip(),
        aspect_ratio=data.aspect_ratio,
        source_version_id=source_id,
    )
    await session.commit()
    await queue.enqueue("render_image", version.id)
    return version


@router.post(
    "/images/{version_id}/edits",
    response_model=ImageVersionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def edit_image(
    version_id: int,
    data: EditImage,
    session: SessionDep,
    queue: QueueDep,
    openrouter: OpenRouterDep,
) -> ImageVersion:
    source = await get_or_404(session, ImageVersion, version_id)
    await _require_image_model(session, openrouter)
    if source.status != "ready":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a finished image can be edited")
    version = await storyboard.create_version(
        session,
        source.panel_id,
        kind="edit",
        instruction=data.instruction.strip(),
        aspect_ratio=source.aspect_ratio,
        source_version_id=source.id,
    )
    await session.commit()
    await queue.enqueue("render_image", version.id)
    return version


@router.post("/images/{version_id}/approve", response_model=ApproveResult)
async def approve_image(version_id: int, session: SessionDep) -> ApproveResult:
    version = await get_or_404(session, ImageVersion, version_id)
    try:
        total = await storyboard.approve(session, version)
    except storyboard.StoryboardError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await session.commit()
    await session.refresh(version)
    return ApproveResult(version=ImageVersionRead.model_validate(version), panel_cost_usd=total)


@router.delete("/images/{version_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(version_id: int, session: SessionDep, settings: SettingsDep) -> None:
    version = await get_or_404(session, ImageVersion, version_id)
    if version.status in ("queued", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Wait for the image to finish first")
    path = version.image_path
    await session.delete(version)
    await session.commit()
    if path:
        (Path(settings.media_dir) / path).unlink(missing_ok=True)

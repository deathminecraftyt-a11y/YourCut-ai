"""Fixtures déterministes du prototype miniature (aucun asset réel)."""
from __future__ import annotations

from dataclasses import replace

from .contract import MiniatureProposal, Rect, TextBlock


def valid_proposal() -> MiniatureProposal:
    """Miniature 1280x720 conforme : texte borné, contraste mesuré
    suffisant, zone sûre, licence prouvée, aperçu encore requis."""
    return MiniatureProposal(
        proposal_id="miniature-demo-1",
        image_asset_id="asset_fond_001",
        canvas_width=1280,
        canvas_height=720,
        text_blocks=(
            TextBlock(
                block_id="titre",
                text="Il danse enfin !",
                bbox=Rect(x=80, y=80, width=760, height=140),
                font_px=72,
                foreground="#FFFFFF",
                bg_sample_color="#1D4ED8",
                bg_sample_count=5000,
            ),
        ),
        image_license="own_work",
        license_evidence_id="preuve_licence_001",
        image_origin="ai_generated",
        ai_disclosure_declared=True,
        reserved_zones=(Rect(x=1120, y=620, width=120, height=64),),
    )


def broken_proposal() -> MiniatureProposal:
    """Une violation par famille principale : doit être BLOCKED."""
    base = valid_proposal()
    bad_block = replace(
        base.text_blocks[0],
        text="INCROYABLE vous ne croirez jamais ce qui arrive ensuite !!!",
        bbox=Rect(x=8, y=8, width=760, height=140),
        foreground="#777777",
        bg_sample_color="#888888",
        bg_sample_count=5000,
    )
    return replace(
        base,
        proposal_id="miniature-demo-broken",
        text_blocks=(bad_block,),
        image_license=None,
        license_evidence_id=None,
        ai_disclosure_declared=False,
        misleading_declared=True,
        request_auto_publish=True,
    )

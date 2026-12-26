"""Devis : informations du vendeur, grille tarifaire et PDF. Les montants sont calcules ici, jamais par l'IA."""

import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Response
from fpdf import FPDF
from fpdf.fonts import FontFace
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.errors import ApiError
from app.models import QuoteSettings
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1/suggestions", tags=["quotes"])

# Exemples affiches tant que rien n'est enregistre.
EXAMPLES = [
    ("Page unique de présentation", "1200"),
    ("Site vitrine, jusqu'à 5 pages", "2500"),
    ("Boutique en ligne, jusqu'à 30 produits", "5000"),
    ("Maintenance, par mois", "300"),
    ("Changement du code couleur", "400"),
    ("Nouvelle direction artistique", "1500"),
    ("Modification de textes ou d'images, par page", "100"),
    ("Ajout d'une page", "400"),
    ("Changement de mise en page, par page", "300"),
]


class Item(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    price: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)


class Settings(BaseModel):
    name: str = Field("", max_length=100)
    address: str = Field("", max_length=200)
    phone: str = Field("", max_length=40)
    email: str = Field("", max_length=100)
    ice: str = Field("", max_length=30)
    tax_id: str = Field("", max_length=30)  # IF
    trade_register: str = Field("", max_length=30)  # RC
    business_tax: str = Field("", max_length=30)  # TP
    vat_rate: Decimal = Field(Decimal("0"), ge=0, le=30, decimal_places=2)
    deposit_rate: Decimal = Field(Decimal("40"), ge=0, le=100, decimal_places=2)
    validity_days: int = Field(30, ge=1, le=365)
    terms: str = Field("", max_length=600)
    items: list[Item] = Field(
        default_factory=lambda: [Item(label=a, price=Decimal(b)) for a, b in EXAMPLES], max_length=50
    )


class Line(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    price: Decimal = Field(ge=0, le=10_000_000, decimal_places=2)
    quantity: Decimal = Field(gt=0, le=10_000, decimal_places=2)


class QuoteIn(BaseModel):
    client_name: str = Field(min_length=1, max_length=100)
    client_details: str = Field("", max_length=200)
    lines: list[Line] = Field(min_length=1, max_length=30)


def cents(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def totals(lines: list[Line], vat_rate: Decimal, deposit_rate: Decimal) -> dict[str, Decimal]:
    net = sum((cents(line.price * line.quantity) for line in lines), Decimal("0"))
    vat = cents(net * vat_rate / 100)
    total = net + vat
    return {"net": net, "vat": vat, "total": total, "deposit": cents(total * deposit_rate / 100)}


def money(value: Decimal) -> str:
    return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " DH"


def safe(text: str) -> str:
    """Les polices standard du PDF sont en Latin-1 : le reste devient « ? »."""
    text = text.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "œ": "oe", "Œ": "Oe", "…": "..."}))
    return text.encode("latin-1", "replace").decode("latin-1")


def render_pdf(settings: Settings, quote: QuoteIn, number: str, today: date) -> bytes:
    green, ink, grey = (23, 89, 74), (27, 42, 73), (90, 100, 120)
    pdf = FPDF(format="A4")
    pdf.set_margins(18, 18, 18)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_page()

    def text(value: str, size: int = 10, bold: bool = False, color=ink, align: str = "L"):
        pdf.set_font("helvetica", "B" if bold else "", size)
        pdf.set_text_color(*color)
        pdf.multi_cell(0, size * 0.5, safe(value), align=align, new_x="LMARGIN", new_y="NEXT")

    text(settings.name, 18, True, green)
    for value in (settings.address, settings.phone, settings.email):
        if value:
            text(value, 9, color=grey)
    ids = [("ICE", settings.ice), ("IF", settings.tax_id), ("RC", settings.trade_register), ("TP", settings.business_tax)]
    line = "   ".join(f"{label} : {value}" for label, value in ids if value)
    if line:
        text(line, 9, color=grey)

    pdf.ln(7)
    text(f"Devis {number}", 15, True)
    until = today + timedelta(days=settings.validity_days)
    text(f"Établi le {today:%d/%m/%Y}, valable jusqu'au {until:%d/%m/%Y}", 9, color=grey)
    pdf.ln(4)
    text("Client", 10, True)
    text(quote.client_name)
    if quote.client_details:
        text(quote.client_details, 9, color=grey)
    pdf.ln(5)

    pdf.set_font("helvetica", "", 10)
    pdf.set_text_color(*ink)
    pdf.set_draw_color(200, 208, 216)
    head = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=green)
    with pdf.table(col_widths=(88, 34, 18, 34), text_align=("LEFT", "RIGHT", "RIGHT", "RIGHT"),
                   headings_style=head, borders_layout="HORIZONTAL_LINES", line_height=7) as table:
        table.row(["Prestation", "Prix unitaire", "Qté", "Montant"])
        for item in quote.lines:
            quantity = f"{item.quantity:f}".rstrip("0").rstrip(".") if "." in f"{item.quantity:f}" else f"{item.quantity:f}"
            table.row([safe(item.label), money(item.price), quantity, money(cents(item.price * item.quantity))])

    amounts = totals(quote.lines, settings.vat_rate, settings.deposit_rate)
    pdf.ln(3)
    if settings.vat_rate:
        text(f"Total HT : {money(amounts['net'])}", align="R")
        text(f"TVA {settings.vat_rate:f} % : {money(amounts['vat'])}", align="R")
    text(f"Total à payer : {money(amounts['total'])}", 13, True, green, align="R")
    if settings.deposit_rate:
        text(f"Acompte à la commande ({settings.deposit_rate:f} %) : {money(amounts['deposit'])}", align="R")

    if settings.terms:
        pdf.ln(6)
        text("Conditions", 10, True)
        text(settings.terms, 9, color=grey)
    pdf.ln(12)
    text("Bon pour accord (date et signature du client) :", 10)
    return bytes(pdf.output())


@router.get("/quote-settings", response_model=Settings)
async def read_settings(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> Settings:
    row = await session.get(QuoteSettings, user_id)
    return Settings.model_validate(row.data) if row else Settings()


@router.put("/quote-settings", response_model=Settings)
async def write_settings(
    data: Settings,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> Settings:
    row = await session.get(QuoteSettings, user_id)
    if row is None:
        row = QuoteSettings(user_id=user_id, last_number=0)
        session.add(row)
    row.data = data.model_dump(mode="json")
    await session.commit()
    return data


async def create_quote(session: AsyncSession, user_id: uuid.UUID, quote: QuoteIn, today: date) -> tuple[str, bytes]:
    # Verrou sur la ligne : deux devis simultanes n'ont pas le meme numero.
    row = await session.scalar(
        select(QuoteSettings).where(QuoteSettings.user_id == user_id).with_for_update()
    )
    settings = Settings.model_validate(row.data) if row else Settings()
    if not settings.name.strip():
        raise ApiError(400, "quote_settings_missing", "Renseignez d'abord votre nom dans la page Devis")
    number = f"DEV-{today.year}-{row.last_number + 1:04d}"
    content = render_pdf(settings, quote, number, today)
    row.last_number += 1
    await session.commit()
    return number, content


@router.post("/quotes")
async def new_quote(
    data: QuoteIn,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> Response:
    number, content = await create_quote(session, user_id, data, date.today())
    return Response(content, media_type="application/pdf", headers={"X-Quote-Number": number})

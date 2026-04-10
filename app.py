import os
import json
import smtplib
import logging
import anthropic
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from flask import Flask, jsonify, request
import pytz

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── CONFIG FROM ENV ──
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
SMTP_EMAIL        = os.environ.get("SMTP_EMAIL", "")        # seu e-mail Outlook
SMTP_PASSWORD     = os.environ.get("SMTP_PASSWORD", "")     # senha ou app password
RECIPIENTS        = os.environ.get("RECIPIENTS", "rafael.brazao@c6bank.com")


# ══════════════════════════════════════════════
#  GERAÇÃO DA NEWSLETTER COM BUSCA WEB REAL
# ══════════════════════════════════════════════
def generate_newsletter():
    logger.info("Iniciando geração da newsletter...")

    tz = pytz.timezone("America/Sao_Paulo")
    today = datetime.now(tz).strftime("%d de %B de %Y")

    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    prompt = f"""Você é um curador editorial especializado. Hoje é {today}.

Use a ferramenta de busca web para encontrar os conteúdos mais relevantes e recentes (últimos 7 dias) sobre:
1. RH e Gestão de Pessoas — tendências, cultura, liderança, futuro do trabalho
2. Comportamento Humano — psicologia, neurociência, produtividade, bem-estar
3. Inteligência Artificial — IA generativa, automação, ferramentas, impactos no trabalho

Busque em fontes confiáveis do Brasil e do mundo: HBR, MIT Technology Review, McKinsey, Fast Company, Exame, Você RH, SHRM, Wired, G1, Folha, etc.

Após as buscas, responda APENAS com JSON válido, sem markdown, sem blocos de código, nesta estrutura exata:

{{"date":"{today}","editorial_summary":"resumo editorial de 3-4 linhas sobre os destaques do dia nessas três áreas","topics":[{{"id":"rh","label":"Recursos Humanos","icon":"💼","articles":[{{"title":"título em português","source":"nome da fonte","language":"PT","summary":"resumo de 2-3 linhas útil para profissionais de RH","url":"https://url-real.com"}},{{"title":"...","source":"...","language":"EN","summary":"...","url":"https://..."}},{{"title":"...","source":"...","language":"PT","summary":"...","url":"https://..."}}]}},{{"id":"comp","label":"Comportamento Humano","icon":"🧠","articles":[{{"title":"...","source":"...","language":"PT","summary":"...","url":"https://..."}},{{"title":"...","source":"...","language":"EN","summary":"...","url":"https://..."}},{{"title":"...","source":"...","language":"PT","summary":"...","url":"https://..."}}]}},{{"id":"ia","label":"Inteligência Artificial","icon":"🤖","articles":[{{"title":"...","source":"...","language":"PT","summary":"...","url":"https://..."}},{{"title":"...","source":"...","language":"EN","summary":"...","url":"https://..."}},{{"title":"...","source":"...","language":"PT","summary":"...","url":"https://..."}}]}}]}}

Regras: mínimo 3, máximo 5 artigos por tema. URLs reais. Títulos e resumos em português."""

    # Multi-turn com web search
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20250305", "name": "web_search"}]

    max_iterations = 10
    iteration = 0

    while iteration < max_iterations:
        iteration += 1
        logger.info(f"Chamada API iteração {iteration}")

        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=4000,
            tools=tools,
            messages=messages
        )

        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "end_turn":
            break

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    logger.info(f"Web search: {getattr(block.input, 'query', '')}")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": "Search executed successfully."
                    })
            if tool_results:
                messages.append({"role": "user", "content": tool_results})
            continue

        break

    # Extrair texto final
    raw_text = ""
    for block in response.content:
        if hasattr(block, "text"):
            raw_text += block.text

    if not raw_text:
        raise ValueError("Resposta vazia da API")

    # Parse JSON robusto
    match_start = raw_text.find("{")
    match_end   = raw_text.rfind("}") + 1
    if match_start == -1:
        raise ValueError("JSON não encontrado na resposta")

    newsletter = json.loads(raw_text[match_start:match_end])
    logger.info("Newsletter gerada com sucesso!")
    return newsletter


# ══════════════════════════════════════════════
#  MONTAR HTML DO E-MAIL
# ══════════════════════════════════════════════
def build_email_html(data):
    topic_colors = {"rh": "#c8401a", "comp": "#1a8c4f", "ia": "#1a4fc8"}

    articles_html = ""
    for topic in data.get("topics", []):
        color = topic_colors.get(topic["id"], "#333")
        articles_html += f"""
        <tr><td style="padding:24px 0 8px">
          <table width="100%" cellpadding="0" cellspacing="0">
            <tr>
              <td style="border-bottom:3px solid {color};padding-bottom:10px">
                <span style="font-size:22px">{topic['icon']}</span>
                <span style="font-family:Georgia,serif;font-size:20px;font-weight:bold;color:#0f0e0c;margin-left:8px">{topic['label']}</span>
              </td>
            </tr>
          </table>
        </td></tr>"""

        for art in topic.get("articles", []):
            lang_badge = f'<span style="background:#ede7d9;color:#6b6358;font-size:10px;padding:2px 6px;border-radius:2px;font-weight:500;letter-spacing:1px">{art.get("language","PT")}</span>'
            articles_html += f"""
        <tr><td style="padding:0 0 12px">
          <table width="100%" cellpadding="16" cellspacing="0" style="background:#ffffff;border:1px solid #c9bfaf;border-radius:4px">
            <tr><td>
              <p style="margin:0 0 6px;font-size:10px;color:#6b6358;letter-spacing:2px;text-transform:uppercase;font-family:Arial,sans-serif">
                {art.get('source','')} &nbsp; {lang_badge}
              </p>
              <p style="margin:0 0 8px;font-family:Georgia,serif;font-size:17px;font-weight:bold;color:#0f0e0c;line-height:1.3">{art.get('title','')}</p>
              <p style="margin:0 0 12px;font-size:13px;color:#3a3630;line-height:1.7;font-family:Arial,sans-serif">{art.get('summary','')}</p>
              {'<a href="'+art["url"]+'" style="font-size:11px;color:#c8401a;font-weight:500;letter-spacing:1px;text-transform:uppercase;text-decoration:none;font-family:Arial,sans-serif">Ler artigo completo →</a>' if art.get("url") else ''}
            </td></tr>
          </table>
        </td></tr>"""

    html = f"""<!DOCTYPE html>
<html><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f5f0e8;font-family:Arial,sans-serif">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#f5f0e8">
<tr><td align="center" style="padding:24px 16px">
<table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%">

  <!-- HEADER -->
  <tr><td style="background:#0f0e0c;padding:32px 32px 24px;border-bottom:4px solid #c8401a;text-align:center">
    <p style="margin:0 0 8px;font-size:10px;letter-spacing:4px;color:#b8963e;text-transform:uppercase;font-family:Arial,sans-serif">Curadoria Inteligente de Conteúdo</p>
    <h1 style="margin:0;font-family:Georgia,serif;font-size:42px;font-weight:900;color:#f5f0e8;letter-spacing:-1px">NEWSLETTER<span style="color:#c8401a">IA</span></h1>
    <p style="margin:8px 0 0;font-size:11px;color:#a09880;letter-spacing:2px;text-transform:uppercase;font-family:Arial,sans-serif">RH · Comportamento Humano · Inteligência Artificial</p>
    <p style="margin:12px 0 0;font-family:Georgia,serif;font-style:italic;font-size:13px;color:#b8963e">{data.get('date','')}</p>
  </td></tr>

  <!-- EDITORIAL -->
  <tr><td style="background:#0f0e0c;padding:0 32px 28px">
    <table width="100%" cellpadding="20" cellspacing="0" style="background:#1a1916;border-radius:4px">
      <tr><td>
        <p style="margin:0 0 8px;font-family:Georgia,serif;font-size:18px;font-weight:bold;color:#f5f0e8">📌 Destaque Editorial</p>
        <p style="margin:0;font-size:13px;color:#c9bfaf;line-height:1.8;font-family:Arial,sans-serif">{data.get('editorial_summary','')}</p>
      </td></tr>
    </table>
  </td></tr>

  <!-- ARTICLES -->
  <tr><td style="padding:8px 32px 32px;background:#f5f0e8">
    <table width="100%" cellpadding="0" cellspacing="0">
      {articles_html}
    </table>
  </td></tr>

  <!-- FOOTER -->
  <tr><td style="background:#0f0e0c;padding:20px 32px;text-align:center">
    <p style="margin:0;font-size:11px;color:#6b6358;letter-spacing:1px;font-family:Arial,sans-serif">NewsletterIA · Curadoria gerada automaticamente com IA</p>
  </td></tr>

</table>
</td></tr>
</table>
</body></html>"""
    return html


# ══════════════════════════════════════════════
#  ENVIO DE E-MAIL VIA OUTLOOK (SMTP)
# ══════════════════════════════════════════════
def send_email(newsletter_data):
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        logger.warning("Credenciais de e-mail não configuradas.")
        return False

    recipients = [r.strip() for r in RECIPIENTS.split(",") if r.strip()]
    tz = pytz.timezone("America/Sao_Paulo")
    subject = f"NewsletterIA — {datetime.now(tz).strftime('%d/%m/%Y')} · RH, Comportamento & IA"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = SMTP_EMAIL
    msg["To"]      = ", ".join(recipients)

    html_content = build_email_html(newsletter_data)
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        with smtplib.SMTP("smtp.office365.com", 587) as server:
            server.starttls()
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, recipients, msg.as_string())
        logger.info(f"E-mail enviado para: {recipients}")
        return True
    except Exception as e:
        logger.error(f"Erro ao enviar e-mail: {e}")
        return False


# ══════════════════════════════════════════════
#  JOB DIÁRIO
# ══════════════════════════════════════════════
def daily_job():
    logger.info("=== Iniciando job diário da newsletter ===")
    try:
        data = generate_newsletter()
        send_email(data)
        logger.info("=== Job diário concluído com sucesso ===")
    except Exception as e:
        logger.error(f"Erro no job diário: {e}")


# ══════════════════════════════════════════════
#  ROTAS DA API
# ══════════════════════════════════════════════
@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "NewsletterIA", "version": "1.0"})


@app.route("/generate", methods=["GET", "POST"])
def api_generate():
    """Gera newsletter sob demanda — chamado pelo app do iPhone"""
    try:
        data = generate_newsletter()
        return jsonify(data)
    except Exception as e:
        logger.error(f"Erro em /generate: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/send", methods=["POST"])
def api_send():
    """Gera e envia e-mail imediatamente"""
    try:
        data = generate_newsletter()
        sent = send_email(data)
        return jsonify({"success": sent, "newsletter": data})
    except Exception as e:
        logger.error(f"Erro em /send: {e}")
        return jsonify({"error": str(e)}), 500


@app.route("/test-email", methods=["POST"])
def api_test_email():
    """Envia e-mail de teste com dados fictícios"""
    test_data = {
        "date": "Teste de Configuração",
        "editorial_summary": "Este é um e-mail de teste do sistema NewsletterIA. Se você está recebendo isso, o envio automático está funcionando corretamente!",
        "topics": [
            {"id": "rh", "label": "Recursos Humanos", "icon": "💼", "articles": [
                {"title": "Teste de configuração — RH", "source": "NewsletterIA", "language": "PT",
                 "summary": "Este é um artigo de teste para verificar se o layout do e-mail está correto.", "url": "https://example.com"}
            ]},
            {"id": "comp", "label": "Comportamento Humano", "icon": "🧠", "articles": [
                {"title": "Teste de configuração — Comportamento", "source": "NewsletterIA", "language": "PT",
                 "summary": "Este é um artigo de teste para verificar se o layout do e-mail está correto.", "url": "https://example.com"}
            ]},
            {"id": "ia", "label": "Inteligência Artificial", "icon": "🤖", "articles": [
                {"title": "Teste de configuração — IA", "source": "NewsletterIA", "language": "PT",
                 "summary": "Este é um artigo de teste para verificar se o layout do e-mail está correto.", "url": "https://example.com"}
            ]}
        ]
    }
    sent = send_email(test_data)
    return jsonify({"success": sent})


# ══════════════════════════════════════════════
#  AGENDADOR — 6H HORÁRIO BRASÍLIA
# ══════════════════════════════════════════════
scheduler = BackgroundScheduler(timezone=pytz.timezone("America/Sao_Paulo"))
scheduler.add_job(
    daily_job,
    CronTrigger(hour=6, minute=0, timezone=pytz.timezone("America/Sao_Paulo")),
    id="newsletter_daily",
    name="Newsletter Diária 6h",
    replace_existing=True
)
scheduler.start()
logger.info("Agendador iniciado: newsletter será enviada todos os dias às 06:00 (Brasília)")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)

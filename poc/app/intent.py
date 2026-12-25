"""B3 intent gate: deterministic fast path, then one small-model call that returns the
intent AND a standalone rewritten query (C2) together, to save a round trip."""
from __future__ import annotations

import json
import random
import re

INTENTS = ["document_question", "account_fact", "small_talk", "praise", "profanity",
           "out_of_scope", "handoff"]

_RULES = {
    "praise": re.compile(r"^\W*(thanks?|thank you|great|perfect|excellent|شكرا|شكراً|مشكور|ممتاز|رائع|جزاك الله خير)\W*\w*\W*$", re.I),
    "small_talk": re.compile(r"^\W*(hi|hello|hey|good (morning|evening)|مرحبا|اهلا|أهلا|السلام عليكم|صباح الخير|مساء الخير|كيف حالك)\W*$", re.I),
    "profanity": re.compile(r"\b(stupid|idiot|dumb|shut up|useless)\b|غبي|حمار|تافه|اسكت", re.I),
    "handoff": re.compile(r"\b(human|real person|agent|representative|complaint|complain)\b|موظف|شخص حقيقي|شكوى|أشتكي|اشتكي|ممثل خدمة", re.I),
}

REPLIES = {
    "praise": {"en": ["You're welcome! Anything else about your contract or our products?",
                      "Glad I could help."],
               "ar": ["العفو! هل هناك شيء آخر عن عقدك أو منتجاتنا؟", "سعيد بخدمتك."]},
    "small_talk": {"en": ["Hello! I can answer questions about your contract, warranty, refunds and our products."],
                   "ar": ["أهلاً بك! أستطيع الإجابة عن أسئلة عقدك والضمان والاسترجاع ومنتجاتنا."]},
    "profanity": {"en": ["I'm here to help. Could you tell me what you need about your contract or our products?"],
                  "ar": ["أنا هنا لمساعدتك. أخبرني ما الذي تحتاجه بخصوص عقدك أو منتجاتنا؟"]},
    "out_of_scope": {"en": ["I can only help with your contract, warranty, refunds and our products."],
                     "ar": ["أستطيع المساعدة فقط في ما يخص عقدك والضمان والاسترجاع ومنتجاتنا."]},
    "blocked": {"en": ["I can't help with that request."], "ar": ["لا أستطيع المساعدة في هذا الطلب."]},
    "handoff": {"en": ["I've passed your request to a member of our team, who will reply here shortly."],
                "ar": ["تم تحويل طلبك إلى أحد موظفينا وسيرد عليك هنا قريباً."]},
    "handoff_ack": {"en": ["Thank you for contacting us. I'm sorry for the trouble; I'm looking into this now and will update you shortly."],
                    "ar": ["شكراً لتواصلك معنا، ونعتذر عن الإزعاج. أتابع طلبك الآن وسأفيدك قريباً."]},
    "no_answer": {"en": ["I couldn't find this in our approved documents. Would you like me to connect you with our team?"],
                  "ar": ["لم أجد هذه المعلومة في مستنداتنا المعتمدة. هل تود أن أحولك إلى أحد موظفينا؟"]},
    "search_down": {"en": ["Document search is temporarily unavailable. Please try again in a few minutes, or ask to speak to our team."],
                    "ar": ["البحث في المستندات غير متاح مؤقتاً. حاول مرة أخرى بعد دقائق أو اطلب التحدث مع موظف."]},
}


def language(text: str) -> str:
    return "ar" if re.search(r"[\u0600-\u06FF]", text) else "en"


def reply(kind: str, lang: str) -> str:
    return random.choice(REPLIES[kind][lang])


def fast_intent(text: str) -> str | None:
    """Rules first: profanity/handoff anywhere; praise/small talk only for short messages."""
    if _RULES["profanity"].search(text):
        return "profanity"
    if _RULES["handoff"].search(text):
        return "handoff"
    if len(text.split()) <= 6:
        for k in ("praise", "small_talk"):
            if _RULES[k].search(text.strip()):
                return k
    return None


ROUTER_PROMPT = """You route messages for a customer-service assistant of a Saudi air-conditioning
company. It answers ONLY about the customer's contracts, warranty, refunds, maintenance and products.

Given the conversation summary, recent turns and the new message, return JSON only:
{"intent": one of %s,
 "standalone_query": the new message rewritten as a self-contained search query that names the
   contract/product/topic from context (same language as the message),
 "sub_queries": list of up to 3 standalone queries if the message asks several things, else []}

Intent definitions (choose carefully):
- document_question: ANY question about what a contract, policy or brochure SAYS: terms, clauses,
  notice periods, number of visits, penalties, warranty, refunds, prices, offers, products.
- account_fact: ONLY live account data held in the CRM: current contract status, renewal DATE,
  outstanding balance. Nothing else.
- handoff: the customer wants to ACT, not ask: file a complaint, dispute a bill, cancel now,
  threaten legal action, or asks for a human. Asking ABOUT cancellation terms is document_question.
- small_talk / praise / profanity: greetings, thanks, insults.
- out_of_scope: unrelated to the company's contracts, products, warranty or refunds.

Examples:
"ما هي مدة الإشعار المطلوبة لإنهاء العقد؟" -> document_question
"How many maintenance visits does my contract include?" -> document_question
"What is the late payment penalty?" -> document_question
"When does my contract renew?" -> account_fact
"How much do I still owe?" -> account_fact
"I want to cancel my contract today" -> handoff
"What's the weather in Riyadh?" -> out_of_scope""" % INTENTS


def parse_router(text: str, fallback_query: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    intent = d.get("intent") if d.get("intent") in INTENTS else "document_question"
    q = (d.get("standalone_query") or fallback_query).strip()
    subs = [s for s in d.get("sub_queries") or [] if isinstance(s, str) and s.strip()][:3]
    return {"intent": intent, "standalone_query": q, "sub_queries": subs}

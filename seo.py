"""What search engines and chat apps see: a description for each page, its preferred address, and which pages to leave out."""

from flask import Response, request, send_from_directory, url_for

import tutorials
from app import FEATURES, app

PAGES = {
    "landing": "Cashlume is a free expense tracker for India. Log spending, set budgets, see what's safe to spend today and plan ahead, in nine languages.",
    "about": "What Cashlume does, how it works and how it looks after your records.",
    "help_centre": "Answers about logging expenses, budgets, payments, security and your data in Cashlume.",
    "tutorials": "Short videos and steps for every Cashlume feature.",
    "feedback": "Tell us how Cashlume is working for you and what to fix next.",
    "terms": "The terms for using Cashlume.",
    "privacy": "What Cashlume keeps, why, and how to download or delete it.",
    "cookies": "The cookies Cashlume uses. No ads and no tracking.",
    "register": "Create a free Cashlume account and start tracking your spending.",
    "login": "Sign in to Cashlume.",
}


def describe():
    """{"text", "address"} for a page anyone can open. address is None for private pages, so links with secret codes are never repeated."""
    end, site = request.endpoint, app.config["SITE_URL"]
    if end == "tutorial" and (item := tutorials.NAMES.get(request.view_args["slug"])):
        text = f"How to use {item['name']} in Cashlume: a short video and simple steps."
    elif end in PAGES:
        text = PAGES[end]
    elif item := next((item for item in FEATURES.values() if item["page"] == end), None):
        text = f"{item['name']}: {item['about'][0].lower() + item['about'][1:]}. Part of Cashlume, a free expense tracker for India."
    else:
        return {"text": PAGES["landing"], "address": None}
    return {"text": text, "address": site + url_for(end, **request.view_args)}


@app.context_processor
def seo_helpers():
    return {"about_page": describe, "site_url": app.config["SITE_URL"]}


@app.route("/robots.txt")
def robots():
    return Response(f"User-agent: *\nDisallow: /api/\nSitemap: {app.config['SITE_URL']}/sitemap.xml\n", mimetype="text/plain")


@app.route("/sitemap.xml")
def sitemap():
    ai, rest = tutorials.shown()
    paths = [url_for(end) for end in (*PAGES, *(item["page"] for item in FEATURES.values()))] + [url_for("tutorial", slug=slug) for slug in (*ai, *rest)]
    rows = "".join(f"<url><loc>{app.config['SITE_URL']}{path}</loc></url>" for path in dict.fromkeys(paths))
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>', mimetype="application/xml")


@app.route("/favicon.ico")
def favicon():
    """Some browsers and apps ask for this address without reading the page."""
    return send_from_directory(app.static_folder, "images/icon-32.png", max_age=86400)

"""Honest form errors, and what search engines and chat apps see."""

import re
from datetime import date

import pytest

import app as site
from test_app import client, join, post, rows  # noqa: F401

CRORE = "The most you can enter is ₹1,00,00,000 (one crore)."


def told(client, url, **form):
    answer = client.get("/")  # clears older messages
    answer = post(client, url, **form)
    return (answer if answer.status_code == 200 else client.get("/")).data.decode().replace("&#39;", "'")


@pytest.mark.parametrize("url, form", [
    ("/expenses/add", {"amount": "10000001", "category": "Food"}), ("/expenses/add", {"amount": "99,99,99,99,999", "category": "Food"}),
    ("/income/add", {"amount": "20000000", "source": "Gift"}), ("/bills/add", {"name": "Rent", "amount": "20000000", "due_day": "1"}),
    ("/goals/add", {"name": "House", "target": "20000000"}), ("/budget", {"monthly_budget": "20000000"}), ("/forecast/balance", {"balance": "20000000"}),
    ("/net-worth/add", {"kind": "Gold", "value": "20000000"}), ("/pocket-money/add", {"name": "Anu", "amount": "20000000", "cadence": "weekly", "due": "2026-12-20"})])
def test_too_large_says_so(client, url, form):  # noqa: F811
    join(client)
    assert CRORE in told(client, url, **form)


def test_the_largest_amount_and_zero(client):  # noqa: F811
    join(client)
    post(client, "/expenses/add", amount="1,00,00,000", category="Food")
    assert [row["amount"] for row in rows("SELECT amount FROM expenses")] == [site.MAX_AMOUNT]
    assert "Enter an amount above zero" in told(client, "/expenses/add", amount="0", category="Food")
    assert client.get("/check?amount=20000000").json["message"] == CRORE


@pytest.mark.parametrize("day", ["", "31-12-2026", "2026-02-30", "0026-12-14", "yesterday"])
def test_a_wrong_date_is_never_swapped_for_today(client, day):  # noqa: F811
    join(client)
    for url, form in (("/expenses/add", {"amount": "5", "category": "Food"}), ("/income/add", {"amount": "5", "source": "Gift"}), ("/cibil-score/add", {"score": "700"})):
        assert "Enter a real date" in told(client, url, date=day, **form)
    assert not rows("SELECT 1 FROM expenses") and not rows("SELECT 1 FROM income") and not rows("SELECT 1 FROM scores")


def test_a_form_without_a_date_box_still_means_today(client):  # noqa: F811
    join(client)
    post(client, "/expenses/add", amount="5", category="Food")
    assert rows("SELECT date FROM expenses")[0]["date"] == date.today().isoformat()


def test_every_public_page_has_its_own_description(client):  # noqa: F811
    addresses = re.findall(r"<loc>(.*?)</loc>", client.get("/sitemap.xml").data.decode())
    assert len(addresses) > 40 and len(set(addresses)) == len(addresses)
    seen = []
    for address in addresses:
        assert address.startswith(site.app.config["SITE_URL"])
        answer = client.get(address.removeprefix(site.app.config["SITE_URL"]))
        page = answer.data.decode()
        assert answer.status_code == 200 and f'rel="canonical" href="{address}"' in page and "noindex" not in page, address
        seen.append(re.search(r'name="description" content="(.+?)"', page)[1])
    assert len(set(seen)) == len(seen) and all(len(text) < 170 for text in seen)
    assert "/sitemap.xml" in client.get("/robots.txt").data.decode()


def test_private_links_and_errors_stay_out_of_search(client):  # noqa: F811
    join(client)
    post(client, "/groups/add", name="Goa", kind="Trip", people="Ravi")
    token = rows("SELECT token FROM groups")[0]["token"]
    page = site.app.test_client().get(f"/groups/join/{token}").data.decode() + client.get("/no-such-page").data.decode()
    assert page.count('content="noindex"') == 2 and 'rel="canonical"' not in page and 'property="og:url"' not in page


def test_icons_and_preview_exist(client):  # noqa: F811
    page = client.get("/").data.decode()
    for path in ["/favicon.ico", *(address.removeprefix(site.app.config["SITE_URL"]) for address in re.findall(r'(?:rel="(?:icon|apple-touch-icon)"[^>]*href|property="og:image" content)="(.+?)"', page))]:
        assert client.get(path).status_code == 200, path

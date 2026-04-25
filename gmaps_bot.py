import argparse
import asyncio
import csv
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, urljoin

from playwright.async_api import async_playwright


DEFAULT_CATEGORIES = ["Cafe", "Coffee Shop"]
DEFAULT_LOCATIONS = ["Bogor Tengah", "Bogor Timur"]

def classify_website_detail(url):
    res = {
        "rawWebsiteUrl": url,
        "websiteUrl": "-",
        "officialWebsiteUrl": "-",
        "socialUrl": "-",
        "linkInBioUrl": "-",
        "websiteType": "no_website"
    }
    
    if not url or url == "TIDAK ADA":
        return res
        
    domain = urlparse(url).netloc.lower()
    res["websiteUrl"] = url
    
    social_domains = ["instagram.com", "facebook.com", "twitter.com", "tiktok.com", "youtube.com"]
    link_bio_domains = ["linktr.ee", "desty.page", "campsite.bio", "heylink.me", "msha.ke", "beacons.ai", "carrd.co"]
    free_site_domains = ["blogspot.com", "wordpress.com", "wixsite.com", "weebly.com", "business.site", "sites.google.com", "canva.site"]
    
    if any(sd in domain for sd in social_domains):
        res["websiteType"] = "social_only"
        res["socialUrl"] = url
    elif any(ld in domain for ld in link_bio_domains):
        res["websiteType"] = "link_in_bio"
        res["linkInBioUrl"] = url
    elif any(fs in domain for fs in free_site_domains):
        res["websiteType"] = "free_site"
    else:
        res["websiteType"] = "official_domain"
        res["officialWebsiteUrl"] = url
        
    return res

def default_public_business_channels():
    return {
        "Public Business Email": "-",
        "Public Contact Phone": "-",
        "WhatsApp URL": "-",
        "Contact Page URL": "-",
        "About Page URL": "-",
        "Menu Page URL": "-",
        "Order Page URL": "-",
        "Reservation Page URL": "-",
        "Team Page URL": "-",
        "Career Page URL": "-",
        "Instagram Page URL": "-",
        "Facebook Page URL": "-",
        "TikTok Page URL": "-",
        "LinkedIn Company URL": "-",
        "Operations Signals": "-",
        "Business Contact Score": 0,
        "Business Contact Summary": "Belum ada jalur kontak bisnis publik yang terdeteksi."
    }

def normalize_text_spaces(value):
    return re.sub(r"\s+", " ", value or "").strip()

def first_or_dash(values):
    return values[0] if values else "-"

def choose_primary_outreach_channel(lead):
    candidates = [
        ("WhatsApp Business", lead.get("WhatsApp URL", "-")),
        ("Nomor Telepon Bisnis", lead.get("Phone", "-")),
        ("Email Bisnis", lead.get("Public Business Email", "-")),
        ("Halaman Kontak", lead.get("Contact Page URL", "-")),
        ("Instagram Bisnis", lead.get("Instagram Page URL", "-")),
        ("Social URL", lead.get("Social URL", "-")),
    ]
    for label, value in candidates:
        if value and value != "-":
            return label, value
    return "Manual Review", "-"

def classify_business_offer(lead):
    website_type = lead["Website Type"]
    review_count = lead["Review Count"]
    has_contact_stack = any(
        lead.get(key, "-") != "-"
        for key in ["Phone", "Public Business Email", "WhatsApp URL", "Contact Page URL"]
    )
    has_conversion_pages = any(
        lead.get(key, "-") != "-"
        for key in ["Menu Page URL", "Order Page URL", "Reservation Page URL"]
    )

    if website_type in {"no_website", "social_only", "link_in_bio"}:
        lead_segment = "Website Rental Lead"
        recommended_offer = "Website sewa + landing page + CTA WhatsApp"
        website_rental_fit = "High"
    elif website_type == "free_site":
        lead_segment = "Website Upgrade Lead"
        recommended_offer = "Upgrade ke domain resmi + pusat update menu/promo"
        website_rental_fit = "Medium"
    else:
        lead_segment = "POS/Operations Lead"
        recommended_offer = "AI Office + dashboard operasional + update konten"
        website_rental_fit = "Low"

    if has_contact_stack and (review_count >= 50 or has_conversion_pages):
        ai_office_fit = "High"
    elif has_contact_stack or review_count >= 20:
        ai_office_fit = "Medium"
    else:
        ai_office_fit = "Low"

    return lead_segment, recommended_offer, website_rental_fit, ai_office_fit

def build_negotiation_notes(lead, primary_channel_label):
    notes = []
    if lead["Website Type"] in {"no_website", "social_only", "link_in_bio"}:
        notes.append("Masuk dengan angle: bisnis aktif di Maps tapi belum punya website resmi yang mengarahkan penjualan.")
    elif lead["Website Type"] == "free_site":
        notes.append("Masuk dengan angle: website sekarang masih basic/gratisan dan bisa dinaikkan ke domain resmi.")
    else:
        notes.append("Masuk dengan angle: website sudah ada, tapi update konten dan operasional bisa dipusatkan di AI Office.")

    if lead.get("Competitive Gap", "-") not in {"-", "", "Persaingan setara."}:
        notes.append(f"Gunakan gap pesaing: {lead['Competitive Gap']}")

    if lead.get("Business Contact Summary", "-") not in {"-", ""}:
        notes.append(f"Kontak publik terdeteksi: {lead['Business Contact Summary']}")

    notes.append(f"Channel pendekatan utama: {primary_channel_label}.")
    return " ".join(notes)

async def extract_public_business_channels(context, web_data):
    details = default_public_business_channels()
    website_url = web_data["websiteUrl"]
    website_type = web_data["websiteType"]

    if website_type == "social_only":
        social_url = web_data["socialUrl"]
        lower = social_url.lower() if social_url and social_url != "-" else ""
        if "instagram.com" in lower:
            details["Instagram Page URL"] = social_url
        elif "facebook.com" in lower:
            details["Facebook Page URL"] = social_url
        elif "tiktok.com" in lower:
            details["TikTok Page URL"] = social_url
        details["Business Contact Score"] = 10
        details["Business Contact Summary"] = "Kontak bisnis publik terbatas ke sosial media."
        return details

    if website_type == "link_in_bio":
        details["Business Contact Score"] = 5
        details["Business Contact Summary"] = "Terdeteksi link-in-bio, perlu cek manual jalur kontak bisnis."
        return details

    if website_type not in {"official_domain", "free_site"} or not website_url or website_url == "-":
        return details

    site_page = await context.new_page()
    score = 0
    summary = []

    try:
        await site_page.goto(website_url, wait_until="domcontentloaded", timeout=12000)
        await site_page.wait_for_timeout(1200)
        current_url = site_page.url

        body_text = ""
        if await site_page.locator("body").count() > 0:
            body_text = normalize_text_spaces(await site_page.locator("body").inner_text())

        html = await site_page.content()
        raw_links = await site_page.locator("a[href]").evaluate_all(
            "(els) => els.map((el) => el.getAttribute('href')).filter(Boolean)"
        )
        links = []
        for href in raw_links:
            absolute = urljoin(current_url, href)
            if absolute not in links:
                links.append(absolute)

        emails = []
        for email in re.findall(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", html, flags=re.I):
            email_lower = email.lower()
            if email_lower not in {"example@example.com", "hello@example.com"} and email not in emails:
                emails.append(email)

        phone_candidates = re.findall(r"(?:\+62|62|0)[0-9\-\s()]{7,}", body_text)
        cleaned_phones = []
        for phone in phone_candidates:
            normalized = re.sub(r"[^0-9+]", "", phone)
            if len(normalized) >= 10 and normalized not in cleaned_phones:
                cleaned_phones.append(normalized)

        details["Public Business Email"] = first_or_dash(emails)
        details["Public Contact Phone"] = first_or_dash(cleaned_phones)

        link_rules = [
            ("WhatsApp URL", ["wa.me/", "api.whatsapp.com", "whatsapp.com"]),
            ("Instagram Page URL", ["instagram.com"]),
            ("Facebook Page URL", ["facebook.com"]),
            ("TikTok Page URL", ["tiktok.com"]),
            ("LinkedIn Company URL", ["linkedin.com/company"]),
        ]
        for field, needles in link_rules:
            for link in links:
                lower_link = link.lower()
                if any(needle in lower_link for needle in needles):
                    details[field] = link
                    break

        page_rules = [
            ("Contact Page URL", ["contact", "kontak", "hubungi"]),
            ("About Page URL", ["about", "tentang"]),
            ("Menu Page URL", ["menu", "catalog", "katalog"]),
            ("Order Page URL", ["order", "pesan", "shop"]),
            ("Reservation Page URL", ["reservation", "reserve", "booking", "book"]),
            ("Team Page URL", ["team", "staff", "karyawan", "our-team", "management"]),
            ("Career Page URL", ["career", "karir", "job", "loker", "vacancy", "hiring", "recruitment"]),
        ]
        for field, keywords in page_rules:
            for link in links:
                lower_link = link.lower()
                if any(keyword in lower_link for keyword in keywords):
                    details[field] = link
                    break

        if details["Public Business Email"] != "-":
            score += 25
            summary.append("email bisnis publik tersedia")
        if details["Public Contact Phone"] != "-":
            score += 15
            summary.append("nomor kontak muncul di website")
        if details["WhatsApp URL"] != "-":
            score += 15
            summary.append("WhatsApp CTA tersedia")
        if details["Contact Page URL"] != "-":
            score += 10
            summary.append("halaman kontak tersedia")
        if details["Menu Page URL"] != "-":
            score += 10
            summary.append("menu/katalog online tersedia")
        if details["Order Page URL"] != "-":
            score += 10
            summary.append("order page tersedia")
        if details["Reservation Page URL"] != "-":
            score += 10
            summary.append("reservation page tersedia")
        if details["Team Page URL"] != "-":
            score += 5
            summary.append("halaman tim tersedia")
        if details["Career Page URL"] != "-":
            score += 5
            summary.append("halaman karier tersedia")
        if details["Instagram Page URL"] != "-":
            score += 5
            summary.append("Instagram terhubung")
        if details["LinkedIn Company URL"] != "-":
            score += 5
            summary.append("LinkedIn company tersedia")

        details["Business Contact Score"] = score
        details["Operations Signals"] = ", ".join(
            [
                signal
                for signal in [
                    "team page" if details["Team Page URL"] != "-" else "",
                    "career page" if details["Career Page URL"] != "-" else "",
                    "menu page" if details["Menu Page URL"] != "-" else "",
                    "order page" if details["Order Page URL"] != "-" else "",
                    "reservation page" if details["Reservation Page URL"] != "-" else "",
                ]
                if signal
            ]
        ) or "-"
        if summary:
            details["Business Contact Summary"] = ", ".join(summary)
        else:
            details["Business Contact Summary"] = "Website ada, tapi jalur kontak bisnis publik belum banyak terdeteksi."
    except Exception as e:
        details["Business Contact Summary"] = f"Gagal cek website bisnis publik: {e}"
    finally:
        await site_page.close()

    return details

def parse_csv_list(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def parse_args():
    parser = argparse.ArgumentParser(
        description="Google Maps lead scraper untuk bisnis publik."
    )
    parser.add_argument(
        "--categories",
        default=",".join(DEFAULT_CATEGORIES),
        help="Daftar kategori dipisah koma. Contoh: 'Cafe,Coffee Shop'",
    )
    parser.add_argument(
        "--locations",
        default=",".join(DEFAULT_LOCATIONS),
        help="Daftar lokasi dipisah koma. Contoh: 'Bogor Tengah,Bogor Timur'",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Jalankan browser Playwright dalam mode headless.",
    )
    parser.add_argument(
        "--export-dir",
        default="",
        help="Folder output CSV/JSON. Default: ./gmaps_exports",
    )
    return parser.parse_args()


async def scrape_gmaps(categories=None, locations=None, headless=False, export_dir=""):
    categories = categories or DEFAULT_CATEGORIES
    locations = locations or DEFAULT_LOCATIONS
    
    scraped_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    export_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    semua_data = []
    seen_places = set()
    
    stats = {
        "total_ditemukan": 0,
        "total_duplikat": 0,
        "hot_lead": 0,
        "warm_lead": 0,
        "kalah_online_presence": 0,
        "official_web": 0,
        "website_rental_lead": 0,
        "pos_operations_lead": 0,
        "low_priority_segment": 0
    }

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(locale="id-ID")
        page = await context.new_page()

        for loc in locations:
            for cat in categories:
                keyword = f"{cat} di {loc} Bogor"
                url = f"https://www.google.com/maps/search/{keyword.replace(' ', '+')}"
                print(f"\n=============================================")
                print(f"Mencari: {keyword}")
                print(f"=============================================")
                
                await page.goto(url)
                
                try:
                    await page.wait_for_selector('div[role="feed"]', timeout=10000)
                except Exception:
                    print(f"Pencarian {keyword} kosong atau lambat.")
                    continue
                
                feed_selector = 'div[role="feed"]'
                for _ in range(7):
                    try:
                        await page.locator(feed_selector).evaluate('(el) => el.scrollTop = el.scrollHeight')
                        await page.wait_for_timeout(2500)
                    except:
                        break
                
                places = await page.locator('a[href*="/maps/place/"]').all()
                
                for place in places:
                    try:
                        nama_toko = await place.get_attribute('aria-label')
                        if not nama_toko:
                            continue
                            
                        await place.scroll_into_view_if_needed()
                        await place.click()
                        await page.wait_for_timeout(2000)
                        
                        gmaps_url = page.url
                        
                        no_telp = "-"
                        phone_locator = page.locator('button[data-item-id^="phone:tel:"]').first
                        if await phone_locator.count() > 0:
                            phone_item_id = await phone_locator.get_attribute('data-item-id')
                            if phone_item_id:
                                no_telp = phone_item_id.replace("phone:tel:", "")
                            
                        alamat = "-"
                        address_locator = page.locator('button[data-item-id="address"]').first
                        if await address_locator.count() > 0:
                            alamat_text = await address_locator.inner_text()
                            alamat = alamat_text.replace("\n", " ").replace("Alamat: ", "").strip()
                            
                        dedupe_key = f"{nama_toko.lower()}|{no_telp}|{alamat}"
                        if dedupe_key in seen_places:
                            stats["total_duplikat"] += 1
                            continue
                        seen_places.add(dedupe_key)
                        stats["total_ditemukan"] += 1

                        website_url = "TIDAK ADA"
                        website_locator = page.locator('a[data-item-id="authority"]').first
                        if await website_locator.count() > 0:
                            website_href = await website_locator.get_attribute('href')
                            if website_href:
                                website_url = website_href
                        
                        rating = 0.0
                        review_count = 0
                        rating_locator = page.locator('div.F7nice').first
                        if await rating_locator.count() > 0:
                            rating_text = (await rating_locator.inner_text()).replace(",", ".").replace("\n", "")
                            match_rating = re.search(r'([\d.]+)', rating_text)
                            match_review = re.search(r'\(([\d.,]+)\)', rating_text)
                            if match_rating: rating = float(match_rating.group(1))
                            if match_review: review_count = int(match_review.group(1).replace(".", "").replace(",", ""))

                        opening_hours = "Tidak ada info"
                        if await page.locator('div[aria-label*="Buka"]').count() > 0:
                            opening_hours = "Tersedia"
                            
                        web_data = classify_website_detail(website_url)
                        public_channels = await extract_public_business_channels(context, web_data)
                        
                        # Base Score
                        score = 0
                        reason = []
                        w_type = web_data["websiteType"]
                        
                        if w_type == "no_website":
                            score += 40
                            reason.append("Tidak punya website resmi")
                        elif w_type in ["social_only", "link_in_bio"]:
                            score += 25
                            reason.append(f"Hanya punya {w_type.replace('_', ' ')}")
                        elif w_type == "free_site":
                            score += 20
                            reason.append("Menggunakan website gratisan")
                        elif w_type == "official_domain":
                            score -= 30
                            reason.append("Sudah punya domain resmi")
                            
                        if rating >= 4.3:
                            score += 20
                        if review_count >= 50:
                            score += 20
                        if no_telp and no_telp != "-":
                            score += 15
                            reason.append("Punya nomor telepon")
                        
                        semua_data.append({
                            "Business Name": nama_toko,
                            "Category": cat,
                            "Address": alamat,
                            "City": loc,
                            "Phone": no_telp,
                            "Website Type": w_type,
                            "Website URL": web_data["websiteUrl"],
                            "Official Website URL": web_data["officialWebsiteUrl"],
                            "Social URL": web_data["socialUrl"],
                            "Link In Bio URL": web_data["linkInBioUrl"],
                            "Raw Website URL": web_data["rawWebsiteUrl"],
                            "Google Maps URL": gmaps_url,
                            "Rating": rating,
                            "Review Count": review_count,
                            "Opening Hours": opening_hours,
                            "Public Business Email": public_channels["Public Business Email"],
                            "Public Contact Phone": public_channels["Public Contact Phone"],
                            "WhatsApp URL": public_channels["WhatsApp URL"],
                            "Contact Page URL": public_channels["Contact Page URL"],
                            "About Page URL": public_channels["About Page URL"],
                            "Menu Page URL": public_channels["Menu Page URL"],
                            "Order Page URL": public_channels["Order Page URL"],
                            "Reservation Page URL": public_channels["Reservation Page URL"],
                            "Team Page URL": public_channels["Team Page URL"],
                            "Career Page URL": public_channels["Career Page URL"],
                            "Operations Signals": public_channels["Operations Signals"],
                            "Instagram Page URL": public_channels["Instagram Page URL"],
                            "Facebook Page URL": public_channels["Facebook Page URL"],
                            "TikTok Page URL": public_channels["TikTok Page URL"],
                            "LinkedIn Company URL": public_channels["LinkedIn Company URL"],
                            "Business Contact Score": public_channels["Business Contact Score"],
                            "Business Contact Summary": public_channels["Business Contact Summary"],
                            "Base Score": score,
                            "Reason List": reason,
                            "Scraped At": scraped_at,
                            "Search Keyword": keyword
                        })
                            
                    except Exception as e:
                        toko_log = nama_toko if 'nama_toko' in locals() and nama_toko else "nama_toko_tidak_terbaca"
                        print(f"Gagal mengekstrak data satu tempat ({toko_log}), lanjut... Error: {e}")

        await browser.close()
        
        # ==========================================
        # POST PROCESSING: Analisis Pesaing & Gap
        # ==========================================
        print("\nMelakukan analisis pesaing terdekat dan kalkulasi final skor...")
        final_data = []
        
        for lead in semua_data:
            # Cari pesaing (Kategori dan Kota sama, namun nama bisnis berbeda)
            competitors = [c for c in semua_data if c["Category"] == lead["Category"] and c["City"] == lead["City"] and c["Business Name"] != lead["Business Name"]]
            
            # Urutkan kompetitor: yang punya official web, rating tertinggi, review terbanyak
            competitors.sort(key=lambda x: (x["Website Type"] == "official_domain", x["Rating"], x["Review Count"]), reverse=True)
            top_competitors = competitors[:3] # Ambil 3 pesaing teratas
            
            comp_texts = []
            competitor_has_official = False
            competitor_stronger = False
            
            for c in top_competitors:
                status_web = "punya domain resmi" if c["Website Type"] == "official_domain" else "belum punya website resmi"
                comp_texts.append(f"- {c['Business Name']}: {status_web}")
                if c["Website Type"] == "official_domain":
                    competitor_has_official = True
                if c["Rating"] > lead["Rating"] or c["Review Count"] > lead["Review Count"]:
                    competitor_stronger = True
            
            # Kalkulasi Tambahan Lead Score dari Kondisi Persaingan
            final_score = lead["Base Score"]
            gap_reason = []
            
            if lead["Website Type"] in ["no_website", "social_only", "link_in_bio"] and competitor_has_official:
                final_score += 25
                gap_reason.append(f"Pesaing sekitar sudah punya website resmi, sedangkan bisnis ini belum.")
            
            if lead["Rating"] >= 4.0 and lead["Website Type"] in ["no_website", "social_only", "link_in_bio"]:
                final_score += 20
                
            if competitor_stronger:
                final_score += 15
                gap_reason.append(f"Kalah online presence dibanding pesaing sekitar (review/rating lebih rendah atau kalah fitur web).")
            
            if lead["Phone"] != "-":
                final_score += 10
                gap_reason.append("Sangat prospek ditawarkan landing page/menu online CTA WhatsApp.")
            
            # Tentukan Final Status Lead
            status = "Low Priority"
            if final_score >= 80:
                status = "Hot Lead"
                stats["hot_lead"] += 1
            elif final_score >= 50:
                status = "Warm Lead"
                stats["warm_lead"] += 1
                
            if competitor_has_official or competitor_stronger:
                stats["kalah_online_presence"] += 1
                
            if lead["Website Type"] == "official_domain":
                stats["official_web"] += 1
                
            # Draft Outreach Otomatis
            draft = "Tidak direkomendasikan."
            if status in ["Hot Lead", "Warm Lead"]:
                draft = f"Halo kak, saya lihat {lead['Business Name']} sudah aktif di Google Maps, tapi beberapa {lead['Category'].lower()} sekitar sudah punya website/menu online. Saya bisa bantu buat website sederhana supaya customer lebih mudah lihat menu, lokasi, promo, dan langsung order via WhatsApp."
                
            # Formatting untuk console & export
            pesaing_str = "\n  ".join(comp_texts) if comp_texts else "- Tidak ada pesaing dominan terdeteksi di area ini."
            gap_str = " ".join(gap_reason) if gap_reason else "Persaingan setara."
            
            lead["Lead Score"] = final_score
            lead["Lead Status"] = status
            lead["Competitors Nearby"] = pesaing_str
            lead["Competitive Gap"] = gap_str
            lead["Opportunity Reason"] = ", ".join(lead["Reason List"])
            lead["Draft Outreach"] = draft
            lead_segment, recommended_offer, website_rental_fit, ai_office_fit = classify_business_offer(lead)
            primary_channel_label, primary_channel_value = choose_primary_outreach_channel(lead)
            lead["Lead Segment"] = lead_segment
            lead["Recommended Offer"] = recommended_offer
            lead["Website Rental Fit"] = website_rental_fit
            lead["AI Office Fit"] = ai_office_fit
            lead["Primary Outreach Channel"] = primary_channel_label
            lead["Primary Outreach Value"] = primary_channel_value
            lead["Negotiation Notes"] = build_negotiation_notes(lead, primary_channel_label)

            if lead_segment in {"Website Rental Lead", "Website Upgrade Lead"}:
                stats["website_rental_lead"] += 1
            elif lead_segment == "POS/Operations Lead":
                stats["pos_operations_lead"] += 1
            else:
                stats["low_priority_segment"] += 1
            
            final_data.append(lead)
            
            # Print Console Output Sesuai Format Ekspektasi Anda
            if status in ["Hot Lead", "Warm Lead"]:
                print(f"\n[{status.upper()}] Score: {final_score}")
                print(f"Nama: {lead['Business Name']}")
                print(f"Telp: {lead['Phone']}")
                print(f"Website Type: {lead['Website Type']}")
                print(f"Website URL: {lead['Website URL']}")
                print(f"Official Website: {lead['Official Website URL']}")
                print(f"Social URL: {lead['Social URL']}")
                print(f"Email Bisnis: {lead['Public Business Email']}")
                print(f"WhatsApp URL: {lead['WhatsApp URL']}")
                print(f"Contact Page: {lead['Contact Page URL']}")
                print(f"Business Contact Summary: {lead['Business Contact Summary']}")
                print(f"Lead Segment: {lead['Lead Segment']}")
                print(f"Recommended Offer: {lead['Recommended Offer']}")
                print(f"Primary Outreach: {lead['Primary Outreach Channel']} -> {lead['Primary Outreach Value']}")
                print(f"Maps: {lead['Google Maps URL']}")
                print(f"Reason: {lead['Opportunity Reason']}")
                print(f"Masalah Kompetisi: {gap_str}")
                print(f"Negotiation Notes: {lead['Negotiation Notes']}")
                print(f"Pesaing dekat:\n  {pesaing_str}")

        print("\n==============================")
        print("SUMMARY AKHIR")
        print("==============================")
        print(f"Total bisnis diproses: {stats['total_ditemukan']}")
        print(f"Total duplikat dihapus: {stats['total_duplikat']}")
        print(f"Total Hot Lead: {stats['hot_lead']}")
        print(f"Total Warm Lead: {stats['warm_lead']}")
        print(f"Total kalah online presence dari pesaing: {stats['kalah_online_presence']}")
        print(f"Total punya Official Web: {stats['official_web']}")
        print(f"Total Website Rental / Upgrade Lead: {stats['website_rental_lead']}")
        print(f"Total POS/Operations Lead: {stats['pos_operations_lead']}")
        print(f"Total segment low priority: {stats['low_priority_segment']}")
        
        # Sort untuk mengambil Top Prospek
        final_data.sort(key=lambda x: x["Lead Score"], reverse=True)
        print("\n[TOP 5 PROSPEK TERBESAR]")
        for i, ld in enumerate(final_data[:5]):
            print(f"{i+1}. {ld['Business Name']} (Score: {ld['Lead Score']})")

        if final_data:
            # Bersihkan variabel temporary yang tidak perlu diexport
            for ld in final_data:
                del ld["Base Score"]
                del ld["Reason List"]

            output_dir = (
                Path(export_dir).expanduser().resolve()
                if export_dir
                else Path(__file__).resolve().parent / "gmaps_exports"
            )
            output_dir.mkdir(parents=True, exist_ok=True)

            csv_path = output_dir / f"crm_prospek_bogor_{export_timestamp}.csv"
            json_path = output_dir / f"crm_prospek_bogor_{export_timestamp}.json"

            keys = final_data[0].keys()
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                dict_writer = csv.DictWriter(f, fieldnames=keys)
                dict_writer.writeheader()
                dict_writer.writerows(final_data)
                
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(final_data, f, ensure_ascii=False, indent=4)
                
            print(f"\n[INFO] Data lengkap tersimpan di:\n- {csv_path}\n- {json_path}")

if __name__ == "__main__":
    args = parse_args()
    asyncio.run(
        scrape_gmaps(
            categories=parse_csv_list(args.categories),
            locations=parse_csv_list(args.locations),
            headless=args.headless,
            export_dir=args.export_dir,
        )
    )

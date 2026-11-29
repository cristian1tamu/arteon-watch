"""Extract listing facts from public JSON-LD and inventory microdata."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, quote

VIN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")


class Node:
    def __init__(self, tag="root", attrs=(), parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs), parent
        self.children = []

    def text(self):
        return " ".join(c if isinstance(c, str) else c.text() for c in self.children if isinstance(c, str) or c.tag not in ("script", "style"))

    def walk(self):
        yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.walk()


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = self.current = Node()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
            self.current = node

    def handle_startendtag(self, tag, attrs):
        self.current.children.append(Node(tag, attrs, self.current))

    def handle_endtag(self, tag):
        node = self.current
        while node.parent:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        self.current.children.append(data)

    def links(self):
        return [n.attrs["href"] for n in self.root.walk() if n.tag == "a" and "href" in n.attrs]


def walk_json(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk_json(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_json(v)


def scalar(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("value") or ""
    return value if isinstance(value, (str, int, float)) else ""


def number(value):
    s = str(scalar(value)).strip().replace(",", "").removeprefix("$")
    if not re.fullmatch(r"\d+(?:\.\d{1,2})?", s):
        return None
    value = float(s)
    return int(value) if value.is_integer() else value


def normalize(raw, url, source, text=""):
    vin = str(raw.get("vehicleIdentificationNumber", "")).upper().strip()
    name = str(scalar(raw.get("name", "")))
    model = str(scalar(raw.get("model", "")))
    if not VIN.fullmatch(vin) or "arteon" not in (name + " " + model).lower():
        return None
    offers = raw.get("offers", {})
    if isinstance(offers, list):
        offers = offers[0] if len(offers) == 1 else {}
    if not isinstance(offers, dict):
        offers = {}
    year = number(raw.get("vehicleModelDate"))
    if year is None:
        m = re.search(r"\b(20\d{2})\b", name)
        year = int(m[1]) if m else None
    trim_text = name + " " + str(scalar(raw.get("vehicleConfiguration", "")))
    trim = "SEL Premium R-Line" if re.search(r"SEL\s+Premium\s+R[- ]Line", trim_text, re.I) else "SEL R-Line" if re.search(r"SEL\s+R[- ]Line", trim_text, re.I) else "Unknown"
    drive = str(raw.get("driveWheelConfiguration", "")) + " " + trim_text
    drivetrain = "4Motion / AWD" if re.search(r"AllWheelDrive|\bAWD\b|4MOTION|all.wheel", drive, re.I) else "FWD" if re.search(r"FrontWheelDrive|\bFWD\b", drive, re.I) else None
    odometer = raw.get("mileageFromOdometer", {})
    miles = number(odometer) if isinstance(odometer, dict) and (odometer.get("unitCode") == "SMI" or str(odometer.get("unitText", "")).lower() in ("mi", "miles")) else None
    seller = offers.get("seller") or offers.get("offeredBy") or {}
    if not isinstance(seller, dict):
        seller = {}
    address = seller.get("address", {})
    if not isinstance(address, dict):
        address = {}
    price = number(offers.get("price")) if offers.get("priceCurrency") == "USD" else None
    if price is not None and not 1000 <= price <= 150000:
        price = None
    availability = str(offers.get("availability", "")).rsplit("/", 1)[-1]
    status = "available" if availability in ("InStock", "LimitedAvailability") else "removed" if availability in ("SoldOut", "Discontinued", "OutOfStock") else "unverified"
    desc = str(raw.get("description", ""))
    # Description is VIN-scoped. Never scan generic owner reviews for service issues.
    cpo = "unknown"
    cpo_evidence = None
    if re.search(r"Volkswagen Certified Pre-Owned (?:Details|Limited Warranty)", desc, re.I):
        cpo, cpo_evidence = "vw_advertised", "Listing advertises Volkswagen Certified Pre-Owned"
    elif re.search(r"certified|\bCPO\b", name + " " + str(raw.get("vehicleConfiguration", "")), re.I):
        cpo, cpo_evidence = "dealer_advertised", "Dealer advertises certified; VW program not established"
    # Chapman renders a VIN-specific CPO block; a navigation link alone is insufficient.
    if source.get("adapter") == "chapman" and "/cpo/" in urlsplit(url).path and "Certified Preowned Details" in text and "2-year or 24,000-mile limited warranty" in text:
        cpo, cpo_evidence = "vw_advertised", "VW dealership CPO listing with program details"
    flags = []
    for pattern, label in [(r"(?:lowered|coilover|modified suspension)", "Suspension modification mentioned"), (r"(?:HVAC|air.condition|compressor|evaporator).{0,50}(?:replac|repair)|(?:replac|repair).{0,50}(?:HVAC|compressor|evaporator)", "HVAC repair mentioned"), (r"(?:engine|transmission).{0,30}(?:replac|repair)", "Major drivetrain service mentioned")]:
        if re.search(pattern, desc, re.I):
            flags.append({"label": label, "basis": "Dealer listing description; verify the service report", "source_url": url})
    warranty = "VW CPO program advertised; VIN-specific coverage dates and eligibility unverified" if cpo == "vw_advertised" else "Unknown; obtain written VIN-specific coverage"
    interior = scalar(raw.get("vehicleInteriorColor")) or None
    return {
        "vin": vin, "year": year, "trim": trim, "model": "Volkswagen Arteon", "price": price,
        "mileage": miles, "drivetrain": drivetrain, "exterior": scalar(raw.get("color")) or None,
        "interior": interior, "light_interior": bool(interior and re.search(r"stone|mistral|moonrock|beige|ivory|cream", str(interior), re.I)),
        "dealer": seller.get("name") or source.get("name"),
        "location": ", ".join(str(address[k]) for k in ("addressLocality", "addressRegion") if address.get(k)) or source.get("location"),
        "state": address.get("addressRegion") or source.get("state"), "listing_url": url,
        "availability": status, "cpo": cpo, "cpo_evidence": cpo_evidence, "warranty": warranty,
        "maintenance": [], "service_flags": flags, "maintenance_status": "No verified service report retrieved",
        "price_basis": "Dealer structured advertised USD price; confirm fees and conditions", "reported_days_on_market": None,
    }


def parse_listings(html, url, source):
    page = Page(html)
    nodes = list(page.root.walk())
    text = re.sub(r"\s+", " ", page.root.text())
    records = {}
    for n in nodes:
        if n.tag == "script" and n.attrs.get("type") == "application/ld+json":
            try:
                data = json.loads("".join(c for c in n.children if isinstance(c, str)))
            except (ValueError, TypeError):
                continue
            for raw in walk_json(data):
                if "vehicleIdentificationNumber" not in raw:
                    continue
                # Dealer.com keeps CPO wording in its scoped dealer-comments element.
                raw = dict(raw)
                if source.get("adapter") == "dealer_com":
                    comments = [x.text() for x in nodes if re.fullmatch(r"dealernotes\d+-collapse", x.attrs.get("id", ""))]
                    if comments:
                        raw["description"] = " ".join(comments)
                listing_url = urljoin(url, str(raw.get("url") or url))
                r = normalize(raw, listing_url, source, text)
                if r:
                    records[r["vin"]] = r
    # Dealer-published /llm/inventory pages expose schema.org microdata.
    for item in nodes:
        if item.attrs.get("itemtype", "").rstrip("/").endswith("/Car"):
            props = {}
            for n in item.walk():
                prop = n.attrs.get("itemprop")
                if prop:
                    props[prop] = n.attrs.get("content") or n.attrs.get("href") or n.text().strip()
            raw = {k: props.get(k) for k in ("vehicleIdentificationNumber", "name", "vehicleConfiguration")}
            raw["offers"] = {k: props.get(k) for k in ("price", "priceCurrency", "availability")}
            raw["mileageFromOdometer"] = {"value": props.get("value"), "unitCode": props.get("unitCode")}
            r = normalize(raw, urljoin(url, props.get("url") or url), source)
            if r and r["vin"] not in records:
                records[r["vin"]] = r
    links = page.links()
    if source.get("adapter") == "chapman":
        links += chapman_inventory_links(nodes, url)
    return list(records.values()), links


def chapman_inventory_links(nodes, base):
    """Decode only scalar vehicle references in public Nuxt inventory JSON.

    Prices are deliberately read from the resulting VIN-scoped detail pages,
    not computed from inventory MSRP, discounts, rebates or financing fields.
    """
    links = []
    for node in nodes:
        if node.tag != "script" or node.attrs.get("id") != "__NUXT_DATA__":
            continue
        try:
            data = json.loads("".join(c for c in node.children if isinstance(c, str)))
        except (ValueError, TypeError):
            continue
        if not isinstance(data, list):
            continue
        def scalar_ref(ref):
            if type(ref) is int and 0 <= ref < len(data) and isinstance(data[ref], (str, int, float, bool)):
                return data[ref]
            return None
        for entry in data:
            if not isinstance(entry, dict) or "vin" not in entry:
                continue
            v = {k: scalar_ref(entry.get(k)) for k in ("vin", "year", "make", "model", "stockNumber", "arkona", "isCertified")}
            if not VIN.fullmatch(str(v["vin"])) or v["model"] != "Arteon" or v["make"] != "Volkswagen" or v["year"] not in (2022, 2023):
                continue
            if not all(isinstance(v[k], str) and re.fullmatch(r"[A-Za-z0-9-]+", v[k]) for k in ("stockNumber", "arkona")):
                continue
            kind = "cpo" if v["isCertified"] is True else "used"
            path = "/detail/" + "/".join(quote(str(x), safe="") for x in (kind, v["year"], v["make"], v["model"], v["stockNumber"], v["arkona"]))
            links.append(urljoin(base, path))
    return links


def listing_links(links, base):
    found = set()
    for href in links:
        url = urljoin(base, href).split("#")[0]
        p = urlsplit(url)
        if p.scheme == "https" and p.netloc == urlsplit(base).netloc and "arteon" in p.path.lower() and "/blog/" not in p.path.lower() and (re.search(r"20(?:22|23)", p.path) or re.search(r"[A-HJ-NPR-Z0-9]{17}", p.path.upper())):
            found.add(url)
    return sorted(found)


def recognized_inventory(html):
    """A navigation link saying Inventory is not evidence of an inventory feed."""
    page = Page(html)
    for n in page.root.walk():
        if n.tag == "script" and n.attrs.get("type") == "application/ld+json":
            try:
                data = json.loads("".join(c for c in n.children if isinstance(c, str)))
            except (ValueError, TypeError):
                continue
            if any(VIN.fullmatch(str(r.get("vehicleIdentificationNumber", "")).upper()) for r in walk_json(data)):
                return True
        if n.attrs.get("itemtype", "").rstrip("/").endswith("/Car"):
            if any(x.attrs.get("itemprop") == "vehicleIdentificationNumber" and VIN.fullmatch(x.attrs.get("content") or x.text().strip()) for x in n.walk()):
                return True
    return bool(re.search(r"\b(?:no vehicles|no results|0 vehicles found)\b", page.root.text(), re.I))

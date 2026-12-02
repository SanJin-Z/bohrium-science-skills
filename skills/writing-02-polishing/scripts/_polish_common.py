#!/usr/bin/env python3
"""Shared invariant extraction, normalization, and assembly helpers for writing-02-polishing."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

try:
    import difflib
except ImportError:  # pragma: no cover
    difflib = None  # type: ignore[assignment]

# ---------------------------------------------------------------------------
# Constants: known universal acronyms, headings, Roman numerals, US/UK pairs
# ---------------------------------------------------------------------------

KNOWN_ACRS: set[str] = {
    # Formats, computing, CS/AI
    "PDF", "DNA", "RNA", "CPU", "GPU", "TPU", "NPU", "API", "URL", "URI", "CLI",
    "GUI", "SDK", "IDE", "JSON", "YAML", "HTML", "XML", "TEX", "CSV", "TSV",
    "UTF", "ASCII", "HTTP", "HTTPS", "SQL", "LLM", "LLMS", "NLP", "NLU", "NLG",
    "CNN", "RNN", "LSTM", "GRU", "GAN", "VAE", "GNN", "GCN", "GAT", "MLP",
    "SVM", "KNN", "PCA", "SVD", "BERT", "GPT", "RAG", "RLHF", "SFT", "PPO",
    "DPO", "PEFT", "LORA", "OCR", "VLM", "VIT", "CLIP", "NER", "POS", "ASR",
    "TTS", "BLEU", "ROUGE", "METEOR", "CIDEr", "RMSE", "MSE", "MAE", "MAPE",
    "AUC", "AUROC", "AUPRC", "FPR", "TPR", "FDR", "ROC", "SGD", "ADAM",
    "ADAMW", "CUDA", "RAM", "VRAM", "SSD", "HDD", "RGB", "HSV", "FPS",
    "FLOP", "FLOPS", "GFLOP", "TFLOP", "MMLU", "GSM", "GLUE", "WMT", "SOTA",
    # Statistics, science, medicine, chemistry, physics
    "ANOVA", "MANOVA", "ANCOVA", "SEM", "TEM", "STEM", "AFM", "STM", "XRD",
    "XPS", "FTIR", "NMR", "ESR", "EPR", "UV", "VIS", "NIR", "MRI", "FMRI",
    "CT", "PET", "SPECT", "EEG", "ECG", "EMG", "PCR", "QPCR", "RTPCR",
    "ELISA", "FACS", "CRISPR", "DFT", "TDDFT", "MD", "MC", "QM", "MM",
    "QSAR", "ADMET", "IC50", "EC50", "MIC", "PBS", "DMSO", "ATP", "ADP",
    "NAD", "NADH", "ROS", "HRP", "BSA", "SDS", "PAGE", "HPLC", "LCMS",
    "GCMS", "MALDI", "TOF", "ESI", "TGA", "DSC", "BET", "DLS", "ZETA",
    "LED", "OLED", "CMOS", "MEMS", "RF", "THZ", "GHZ", "MHZ", "KHZ",
    "SI", "STP", "NTP", "RH", "EMF", "AC", "DC", "SNR", "PSNR", "SSIM",
    "ODE", "PDE", "FEM", "CFD", "DFT", "GWAS", "SNP", "RNASEQ", "CHIP",
    "WHO", "FDA", "NIH", "NSF", "CDC", "IEEE", "ACM", "ACL", "EMNLP",
    "NAACL", "ICML", "NEURIPS", "ICLR", "CVPR", "AAAI", "IJCAI", "SIGIR",
    "DOI", "PMID", "PMCID", "ISBN", "ISSN", "ORCID", "ARXIV", "USA", "UK",
    "EU", "UN", "ISO", "IEC", "ASTM", "APA", "MLA", "GBT", "IRB",
}

HEADING_ALLCAPS_STOPWORDS: set[str] = {
    "ABSTRACT", "INTRODUCTION", "BACKGROUND", "METHODS", "METHODOLOGY",
    "MATERIALS", "RESULTS", "DISCUSSION", "CONCLUSION", "CONCLUSIONS",
    "APPENDIX", "REFERENCES", "BIBLIOGRAPHY", "SUMMARY", "ACKNOWLEDGMENTS",
    "ACKNOWLEDGEMENTS", "TABLE", "FIGURE", "SECTION", "NOTE", "NOTES",
    "TODO", "MAIN", "OVERVIEW", "LIMITATIONS", "ETHICS", "FUNDING",
    "CONTRIBUTION", "CONTRIBUTIONS", "AVAILABILITY", "SUPPLEMENT",
    "SUPPLEMENTARY", "EXPERIMENT", "EXPERIMENTS", "EVALUATION", "SETUP",
    "RELATED", "WORK", "FUTURE", "AUTHOR", "AUTHORS", "KEYWORDS", "INDEX",
}

ROMAN_NUMERAL_RE = re.compile(r"^(?:M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))$")

US_UK_PAIRS: list[tuple[str, str]] = [
    ("analyze", "analyse"),
    ("analyzed", "analysed"),
    ("analyzing", "analysing"),
    ("analysis", "analysis"),
    ("optimize", "optimise"),
    ("optimized", "optimised"),
    ("optimizing", "optimising"),
    ("optimization", "optimisation"),
    ("modeling", "modelling"),
    ("modeled", "modelled"),
    ("labeling", "labelling"),
    ("labeled", "labelled"),
    ("behavior", "behaviour"),
    ("behavioral", "behavioural"),
    ("color", "colour"),
    ("favor", "favour"),
    ("favorable", "favourable"),
    ("normalize", "normalise"),
    ("normalized", "normalised"),
    ("normalizing", "normalising"),
    ("normalization", "normalisation"),
    ("generalize", "generalise"),
    ("generalized", "generalised"),
    ("generalization", "generalisation"),
    ("visualize", "visualise"),
    ("visualized", "visualised"),
    ("visualization", "visualisation"),
    ("parameterize", "parameterise"),
    ("parameterized", "parameterised"),
    ("characterize", "characterise"),
    ("characterized", "characterised"),
    ("utilize", "utilise"),
    ("utilized", "utilised"),
    ("center", "centre"),
    ("centered", "centred"),
    ("neighbor", "neighbour"),
    ("neighborhood", "neighbourhood"),
    ("gray", "grey"),
    ("catalog", "catalogue"),
    ("artifact", "artefact"),
    ("program", "programme"),
    ("acknowledgment", "acknowledgement"),
    ("judgment", "judgement"),
    ("defense", "defence"),
    ("offense", "offence"),
    ("fiber", "fibre"),
    ("meter", "metre"),
    ("liter", "litre"),
]

# Remove identity pair ('analysis', 'analysis') if present
US_UK_PAIRS = [(us, uk) for us, uk in US_UK_PAIRS if us != uk]

SMALL_INT_WORDS: dict[str, str] = {
    "1": "one", "2": "two", "3": "three", "4": "four", "5": "five",
    "6": "six", "7": "seven", "8": "eight", "9": "nine",
}
WORD_TO_SMALL_INT: dict[str, str] = {v: k for k, v in SMALL_INT_WORDS.items()}


# ---------------------------------------------------------------------------
# Encoding-safe input reader (.docx + multi-encoding text)
# ---------------------------------------------------------------------------

def read_text_robust(path: Path) -> tuple[str, list[dict[str, str]]]:
    """Read text from .docx or plain text/LaTeX/Markdown with encoding anomaly reporting."""
    anomalies: list[dict[str, str]] = []
    if not path.is_file():
        return "", [{"issue": "missing_file", "detail": f"File does not exist: {path}"}]

    if path.suffix.lower() == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return "", [{"issue": "invalid_docx", "detail": f"Missing word/document.xml in {path.name}"}]
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            paras: list[str] = []
            for p_elem in root.findall(".//w:p", ns):
                runs = [t.text for t in p_elem.findall(".//w:t", ns) if t.text]
                line = "".join(runs).strip()
                if line:
                    paras.append(line)
            return "\n\n".join(paras), anomalies
        except Exception as exc:  # pragma: no cover - defensive fallback
            return "", [{"issue": "docx_read_error", "detail": f"Failed to parse {path.name}: {exc}"}]

    raw = path.read_bytes()
    decoded: str | None = None
    used_encoding = "utf-8"

    # Check UTF-16 BOM explicitly before trying utf-8
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encodings = ["utf-16", "utf-8-sig", "utf-8", "gb18030"]
    else:
        encodings = ["utf-8-sig", "utf-8", "gb18030", "utf-16"]

    for enc in encodings:
        try:
            decoded = raw.decode(enc, errors="strict")
            used_encoding = enc
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        decoded = raw.decode("utf-8", errors="replace")
        used_encoding = "utf-8-replace"
        anomalies.append({
            "issue": "encoding_anomaly",
            "detail": f"Decoded {path.name} with replacement characters; verify garbled tokens manually.",
        })
    elif used_encoding not in ("utf-8", "utf-8-sig"):
        anomalies.append({
            "issue": "encoding_anomaly",
            "detail": f"Input {path.name} used non-UTF-8 encoding ({used_encoding}); normalized to UTF-8.",
        })

    decoded = decoded.replace("\r\n", "\n").replace("\r", "\n")
    if "\ufffd" in decoded and not any(a["issue"] == "encoding_anomaly" for a in anomalies):
        anomalies.append({
            "issue": "encoding_anomaly",
            "detail": f"Replacement character U+FFFD found in {path.name}.",
        })
    ctrl_chars = [ch for ch in decoded if ord(ch) < 32 and ch not in ("\n", "\t")]
    if ctrl_chars:
        anomalies.append({
            "issue": "encoding_anomaly",
            "detail": f"Unexpected control character(s) found in {path.name}; stripped for safety.",
        })
        decoded = "".join(ch for ch in decoded if ord(ch) >= 32 or ch in ("\n", "\t"))

    return decoded, anomalies


# ---------------------------------------------------------------------------
# Citations & Cross-References
# ---------------------------------------------------------------------------

LATEX_CITE_RE = re.compile(
    r"\\(?:cite[a-zA-Z*]*|textcite|parencite|autocite)\s*(?:\[[^\]]*\]\s*)*\{([^}]+)\}"
)
BRACKET_CITE_RE = re.compile(r"\[(\d+(?:\s*[-–—,]\s*\d+)*)\]")
PAREN_AUTHOR_YEAR_RE = re.compile(
    r"\(([^()]*?[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+))?,?\s*\d{4}[a-z]?[^()]*?)\)"
)
NARRATIVE_AUTHOR_YEAR_RE = re.compile(
    r"\b([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+)))\s*\((\d{4}[a-z]?)\)"
)
SINGLE_AUTHOR_YEAR_ITEM_RE = re.compile(
    r"([A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+(?:\s+(?:et\s+al\.|(?:&|and)\s+[A-Z][A-Za-zÀ-ÖØ-öø-ÿ'-]+))?),?\s*(\d{4}[a-z]?)"
)

LATEX_REF_RE = re.compile(r"\\(?:eq|auto|c|C|page)?ref\{([^}]+)\}")
FIG_REF_RE = re.compile(
    r"(?:\b(?:Figs?\.?|Figures?)\s*([S]?\d+(?:\.\d+)?[a-z]?(?:\s*(?:and|&|[-–—,])\s*[S]?\d+(?:\.\d+)?[a-z]?)*)|图\s*([S]?\d+(?:\.\d+)?[a-z]?))",
    re.I,
)
TAB_REF_RE = re.compile(
    r"(?:\b(?:Tab\.?|Tables?)\s*([S]?\d+(?:\.\d+)?[a-z]?)|表\s*([S]?\d+(?:\.\d+)?[a-z]?))",
    re.I,
)
EQ_REF_RE = re.compile(
    r"(?:\b(?:Eqs?\.?|Equations?)\s*[（(]?(\d+(?:\.\d+)?[a-z]?)[)）]?|式\s*[（(]?(\d+(?:\.\d+)?[a-z]?)[)）]?)",
    re.I,
)
SEC_REF_RE = re.compile(
    r"(?:\b(?:Secs?\.?|Sections?)\s*([IVX]+|\d+(?:\.\d+)*)|第\s*(\d+(?:\.\d+)*)\s*[节章])",
    re.I,
)
APP_REF_RE = re.compile(
    r"(?:\b(?:App\.?|Appendix)\s*([A-Z]\d*|\d+)|附录\s*([A-Z]\d*|\d+))",
    re.I,
)


def _norm_author_year(author_part: str, year_part: str) -> str:
    a = re.sub(r"\s*&\s*", " and ", author_part.strip())
    a = re.sub(r"\s+", " ", a).lower()
    return f"ay:{a} ({year_part.lower()})"


def extract_citations(text: str) -> list[str]:
    """Extract canonicalized citations across numeric brackets, LaTeX, and author-year styles."""
    cites: list[str] = []
    for m in LATEX_CITE_RE.finditer(text):
        keys = sorted(k.strip() for k in m.group(1).split(",") if k.strip())
        if keys:
            cites.append("cite:" + ",".join(keys))

    for m in BRACKET_CITE_RE.finditer(text):
        inner = m.group(1)
        inner = re.sub(r"[–—]", "-", inner)
        inner = re.sub(r"\s*,\s*", ",", inner)
        inner = re.sub(r"\s*-\s*", "-", inner)
        cites.append(f"[{inner}]")

    for m in PAREN_AUTHOR_YEAR_RE.finditer(text):
        body = m.group(1)
        for seg in body.split(";"):
            sm = SINGLE_AUTHOR_YEAR_ITEM_RE.search(seg)
            if sm:
                cites.append(_norm_author_year(sm.group(1), sm.group(2)))

    for m in NARRATIVE_AUTHOR_YEAR_RE.finditer(text):
        cites.append(_norm_author_year(m.group(1), m.group(2)))

    return sorted(set(cites))


def extract_refs(text: str) -> list[str]:
    """Extract canonicalized figure, table, equation, section, appendix, and LaTeX \\ref tokens."""
    refs: list[str] = []
    for m in LATEX_REF_RE.finditer(text):
        refs.append(f"latex_ref:{m.group(1).strip()}")

    for m in FIG_REF_RE.finditer(text):
        raw_id = (m.group(1) or m.group(2) or "").strip()
        # Split compound Fig lists like "1 and 2" or "1, 2" while preserving single IDs
        parts = re.split(r"\s*(?:and|&|,)\s*", raw_id, flags=re.I)
        for p in parts:
            p = p.strip()
            if p:
                refs.append(f"fig:{p.lower()}")

    for m in TAB_REF_RE.finditer(text):
        raw_id = (m.group(1) or m.group(2) or "").strip()
        if raw_id:
            refs.append(f"table:{raw_id.lower()}")

    for m in EQ_REF_RE.finditer(text):
        raw_id = (m.group(1) or m.group(2) or "").strip()
        if raw_id:
            refs.append(f"eq:{raw_id.lower()}")

    for m in SEC_REF_RE.finditer(text):
        raw_id = (m.group(1) or m.group(2) or "").strip()
        if raw_id:
            refs.append(f"sec:{raw_id.lower()}")

    for m in APP_REF_RE.finditer(text):
        raw_id = (m.group(1) or m.group(2) or "").strip()
        if raw_id:
            refs.append(f"app:{raw_id.lower()}")

    return sorted(set(refs))


def mask_citations_and_refs(text: str) -> str:
    """Replace citation brackets and LaTeX cite/ref/label commands with placeholders."""
    masked = re.sub(
        r"\\(?:cite[a-zA-Z*]*|textcite|parencite|autocite|label|(?:eq|auto|c|C|page)?ref)\s*(?:\[[^\]]*\]\s*)*\{[^}]+\}",
        " __CITE_REF__ ",
        text,
    )
    masked = BRACKET_CITE_RE.sub(" __BRACKET_CITE__ ", masked)
    return masked


# ---------------------------------------------------------------------------
# Formulas, P-values, Numbers & Units
# ---------------------------------------------------------------------------

DISPLAY_DOLLAR_RE = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$", re.S)
BRACKET_MATH_RE = re.compile(r"\\\[(.+?)\\\]", re.S)
PAREN_MATH_RE = re.compile(r"\\\((.+?)\\\)", re.S)
INLINE_DOLLAR_RE = re.compile(r"(?<!\\)(?<!\$)\$(?!\$)([^$\n]+?)(?<!\\)(?<!\$)\$")
CURRENCY_ONLY_RE = re.compile(r"^\d+(?:,\d{3})*(?:\.\d+)?$")


def extract_formulas(text: str) -> list[str]:
    """Extract normalized LaTeX math spans while ignoring simple currency amounts."""
    formulas: list[str] = []
    work = text
    for pat, wrap in (
        (DISPLAY_DOLLAR_RE, ("$$", "$$")),
        (BRACKET_MATH_RE, ("\\[", "\\]")),
        (PAREN_MATH_RE, ("\\(", "\\)")),
    ):
        for m in pat.finditer(work):
            inner = re.sub(r"\s+", "", m.group(1).strip())
            if inner:
                formulas.append(f"{wrap[0]}{inner}{wrap[1]}")
        work = pat.sub(" ", work)

    for m in INLINE_DOLLAR_RE.finditer(work):
        raw_inner = m.group(1).strip()
        if not raw_inner or CURRENCY_ONLY_RE.match(raw_inner):
            continue
        if re.search(r"[A-Za-z\\^_=<>+\-*/|]", raw_inner):
            inner = re.sub(r"\s+", "", raw_inner)
            formulas.append(f"${inner}$")
    return sorted(formulas)


PVAL_RE = re.compile(
    r"(?<![A-Za-z0-9_])([pP])\s*([<=>≤≥])\s*"
    r"(\d+(?:\.\d+)?\s*[eE]\s*[+-]?\d+|(?:\d+(?:\.\d+)?\s*[×x*]\s*)?10\s*\^?\s*\{?[+-−]?\d+\}?|0?\.\d+)"
)


def extract_pvalues(text: str) -> list[str]:
    """Extract and canonicalize p-value expressions (e.g., p < .05 -> p<0.05)."""
    pvals: list[str] = []
    for m in PVAL_RE.finditer(text):
        op = m.group(2).replace("≤", "<=").replace("≥", ">=")
        val = re.sub(r"\s+", "", m.group(3)).replace("−", "-").replace("×", "x").replace("{", "").replace("}", "")
        if val.startswith("."):
            val = "0" + val
        pvals.append(f"p{op}{val.lower()}")
    return sorted(pvals)


# Combined token scanner to avoid partial/overlapping number matches (e.g., 3e-4 vs 4)
NUMBER_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.])"
    r"("
    r"-?\d+(?:\.\d+)?[eE][+-]?\d+"
    r"|(?<![0-9])\.\d+(?:\s*%)?"
    r"|(?:(?<=^)|(?<=[\s(\[{$\"=<>≤≥±,:;]))-\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:\s*%)?"
    r"|(?:(?<=^)|(?<=[\s(\[{$\"=<>≤≥±,:;]))-\d+(?:\.\d+)?(?:\s*%)?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:\s*%)?"
    r"|\d+(?:\.\d+)?(?:\s*%)?"
    r")"
)


def _normalize_num_token(tok: str) -> str:
    t = re.sub(r"\s+", "", tok).replace(",", "")
    if t.startswith("."):
        t = "0" + t
    elif t.startswith("-."):
        t = "-0" + t[1:]
    return t.lower()


def extract_numbers(text: str) -> list[str]:
    """Extract normalized numbers after masking citations and LaTeX ref/label commands."""
    cleaned = mask_citations_and_refs(text).replace("\u2212", "-")
    nums: list[str] = []
    for m in NUMBER_TOKEN_RE.finditer(cleaned):
        nums.append(_normalize_num_token(m.group(1)))
    return nums


UNIT_PATTERN = (
    r"mg/mL|mg/L|g/L|μg/mL|ug/mL|mol/L|mmol/L|kJ/mol|kcal/mol|km/h|m/s|S/m|W/m|J/kg|g/cm3|kg/m3|"
    r"wt%|vol%|TFLOPs|GFLOPs|FLOPs|Gbps|Mbps|kbps|MeV|GeV|keV|meV|eV|THz|GHz|MHz|kHz|Hz|"
    r"GPa|MPa|kPa|Pa|dBm|dB|mmol|μmol|umol|mol|mM|μM|uM|nM|pM|ppm|ppb|"
    r"kg|mg|μg|ug|ng|pg|km|cm|mm|μm|um|nm|pm|mL|μL|uL|ms|μs|us|ns|ps|fs|sec|min|hrs|hr|"
    r"MJ|kJ|MW|kW|mW|kV|mV|mA|μA|uA|MΩ|kΩ|mT|Oe|TB|GB|MB|KB|fps|bar|atm|Torr|"
    r"°C|°F|℃|degC|Å|Ω|g|m|L|s|h|K|J|W|V|A|T|C|M"
)

NUM_UNIT_RE = re.compile(
    rf"(?<![A-Za-z0-9_.])"
    rf"(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|(?:\d{{1,3}}(?:,\d{{3}})+(?:\.\d+)?))"
    rf"\s*(?:\$\^?\\circ\$|\$)?\s*"
    rf"({UNIT_PATTERN})"
    rf"(?![A-Za-z0-9_])"
)

UNIT_CANON_MAP: dict[str, str] = {
    "um": "μm",
    "ug": "μg",
    "uL": "μL",
    "ul": "μL",
    "us": "μs",
    "uA": "μA",
    "uM": "μM",
    "umol": "μmol",
    "ug/mL": "μg/mL",
    "ml": "mL",
    "degC": "°C",
    "℃": "°C",
    "sec": "s",
    "hr": "h",
    "hrs": "h",
    "MHz": "MHz",
    "GHz": "GHz",
    "kHz": "kHz",
    "THz": "THz",
}

NON_MOLAR_FOLLOWERS_RE = re.compile(r"^\s*(?:parameters?|params?|tokens?|samples?|words?|items?|bytes?)\b", re.I)


def extract_number_units(text: str) -> list[tuple[str, str]]:
    """Extract (normalized_number, canonical_unit) pairs from text."""
    cleaned = mask_citations_and_refs(text).replace("\u2212", "-")
    pairs: list[tuple[str, str]] = []
    for m in NUM_UNIT_RE.finditer(cleaned):
        num = _normalize_num_token(m.group(1))
        raw_unit = m.group(2)
        if raw_unit == "M" and NON_MOLAR_FOLLOWERS_RE.match(cleaned[m.end():]):
            continue
        canon_unit = UNIT_CANON_MAP.get(raw_unit, raw_unit)
        pairs.append((num, canon_unit))
    return sorted(pairs)


def _bare_small_ints_eligible(text: str) -> Counter[str]:
    """Identify bare small integers 1..9 that may legitimately convert to number words."""
    cleaned = mask_citations_and_refs(text).replace("\u2212", "-")
    # Mask p-values and number+unit occurrences and figure/table/eq/sec refs
    cleaned = PVAL_RE.sub(" __PVAL__ ", cleaned)
    cleaned = NUM_UNIT_RE.sub(" __NUMUNIT__ ", cleaned)
    for pat in (FIG_REF_RE, TAB_REF_RE, EQ_REF_RE, SEC_REF_RE, APP_REF_RE):
        cleaned = pat.sub(" __REF__ ", cleaned)
    eligible: Counter[str] = Counter()
    for m in re.finditer(r"(?<![A-Za-z0-9_.-])([1-9])(?![A-Za-z0-9_.%-])", cleaned):
        eligible[m.group(1)] += 1
    return eligible


def numbers_diff(orig: str, rev: str) -> tuple[list[str], list[str]]:
    """Compare numbers between original and revised, allowing APA bare 1-9 word/digit equivalence."""
    orig_cnt = Counter(extract_numbers(orig))
    rev_cnt = Counter(extract_numbers(rev))

    orig_bare = _bare_small_ints_eligible(orig)
    rev_bare = _bare_small_ints_eligible(rev)

    # Cancel digit in orig <-> word in rev
    rev_lower_words = Counter(re.findall(r"\b(?:one|two|three|four|five|six|seven|eight|nine)\b", rev.lower()))
    orig_lower_words = Counter(re.findall(r"\b(?:one|two|three|four|five|six|seven|eight|nine)\b", orig.lower()))

    for digit, word in SMALL_INT_WORDS.items():
        # Digit in orig converted to word in rev
        diff_o = orig_cnt[digit] - rev_cnt[digit]
        if diff_o > 0 and orig_bare[digit] > 0 and rev_lower_words[word] > orig_lower_words[word]:
            avail = min(diff_o, orig_bare[digit], rev_lower_words[word] - orig_lower_words[word])
            orig_cnt[digit] -= avail
        # Word in orig converted to digit in rev
        diff_r = rev_cnt[digit] - orig_cnt[digit]
        if diff_r > 0 and rev_bare[digit] > 0 and orig_lower_words[word] > rev_lower_words[word]:
            avail = min(diff_r, rev_bare[digit], orig_lower_words[word] - rev_lower_words[word])
            rev_cnt[digit] -= avail

    dropped: list[str] = []
    for k, v in (orig_cnt - rev_cnt).items():
        dropped.extend([k] * v)
    added: list[str] = []
    for k, v in (rev_cnt - orig_cnt).items():
        added.extend([k] * v)
    return sorted(dropped), sorted(added)


# ---------------------------------------------------------------------------
# Negation, Hedging, Correlation vs. Causation
# ---------------------------------------------------------------------------

NON_NEG_IDIOM_RE = re.compile(
    r"\b(?:not\s+only|not\s+surprisingly|no\s+doubt|without\s+loss\s+of\s+generality|needless\s+to\s+say)\b|"
    r"未来|不断|不同程度|不尽相同|不同|不仅|不但|不只|不光|不少|不难|不妨|无论|不论|不管|"
    r"无线|无机|无损|无须赘言|不可避免|不可或缺|并行不悖|不言而喻|毫无疑问|不失一般性",
    re.I,
)

GENUINE_NEG_RE = re.compile(
    r"\b(?:not|no|never|neither|nor|without|cannot|can't|don't|doesn't|didn't|"
    r"isn't|aren't|wasn't|weren't|won't|wouldn't|couldn't|shouldn't|"
    r"haven't|hasn't|hadn't|mustn't|needn't|none|nothing|nowhere|"
    r"hardly|seldom|rarely|scarcely|"
    r"lacks?|lacked|lacking|unable|incapable|insignificant|insufficient|"
    r"inconsistent|ineffective|impossible|unlikely|absent|absence|"
    r"omits?|omitted|excludes?|excluded|prevents?|prevented)\b|"
    r"\bfails?\s+to\b|\bfailed\s+to\b|\bfailing\s+to\b|\bfree\s+of\b|\bdevoid\s+of\b|"
    r"没有|并非|缺乏|缺少|难以|未能|无法|排除|否认|不存在|不具备|未见|未观察到|无显著|不|未|无|没",
    re.I,
)


def analyze_negation(text: str) -> tuple[bool, int]:
    """Return (has_negation, negation_count) after masking non-negation idioms."""
    cleaned = NON_NEG_IDIOM_RE.sub(" __IDIOM__ ", text)
    hits = GENUINE_NEG_RE.findall(cleaned)
    return (len(hits) > 0, len(hits))


WEAK_HEDGE_RE = re.compile(
    r"\b(?:may|might|could|suggests?|suggested|indicates?|indicated|appears?|seems?|"
    r"possibly|potentially|likely|unlikely|plausibly|tentatively|preliminarily|"
    r"partially|approximately|roughly)\b|"
    r"\btends?\s+to\b|\bis\s+consistent\s+with\b|\bpoints?\s+to\b|"
    r"可能|或许|也许|提示|表明|倾向于|似乎|有望|初步|在一定程度上",
    re.I,
)

STRONG_CLAIM_RE = re.compile(
    r"\b(?:proves?|proved|proven|demonstrates?|demonstrated|confirms?|confirmed|"
    r"establishes?|established|conclusively|unequivocally|definitively|"
    r"undoubtedly|definitely|always|guarantees?|guaranteed|certainly)\b|"
    r"充分证明|证明了|证实了|确证|必定|毫无疑问|必然|绝对(?!误差|温度|值|零度|精度|湿度|压力|压强|高度|坐标|偏差|强度)",
    re.I,
)

ZH_NON_CORR_RE = re.compile(
    r"相关(?:工作|研究|文献|论文|领域|参数|方法|技术|算法|实验|人员|部门|标准|政策|内容|信息|问题|任务|模块|设置|配置|特征)"
)

CORR_RE = re.compile(
    r"\b(?:correlates?\s+with|correlated\s+with|associated\s+with|linked\s+to|"
    r"association\s+between|correlation\s+between|positively\s+correlated|negatively\s+correlated)\b|"
    r"相关|关联",
    re.I,
)

CAUSE_RE = re.compile(
    r"\b(?:causes?|caused\s+by|leads?\s+to|led\s+to|results?\s+in|resulted\s+in|"
    r"induces?|induced|triggers?|triggered|is\s+driven\s+by)\b|"
    r"\bdrives?\s+(?:the\s+)?(?:increase|decrease|change|growth|improvement|reduction|error|performance|formation|process|mechanism)\b|"
    r"导致|引起|造成|引发|致使|诱发",
    re.I,
)


def has_weak_hedge(text: str) -> bool:
    return bool(WEAK_HEDGE_RE.search(text))


def has_strong_claim(text: str) -> bool:
    return bool(STRONG_CLAIM_RE.search(text))


def has_correlation(text: str) -> bool:
    cleaned = ZH_NON_CORR_RE.sub(" __ZH_REL__ ", text)
    return bool(CORR_RE.search(cleaned))


def has_causation(text: str) -> bool:
    return bool(CAUSE_RE.search(text))


# ---------------------------------------------------------------------------
# Acronym Extraction & Undefined / Order Checking
# ---------------------------------------------------------------------------

ACR_ZH_RE = re.compile(r"([\u4e00-\u9fff]{2,18})\s*[（(]([A-Z][A-Z0-9-]{1,9})[)）]")
ACR_EN_RE = re.compile(r"([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z0-9-]+){0,6})\s*[（(]([A-Z][A-Z0-9-]{1,9})[)）]")
ACR_REV_RE = re.compile(r"\b([A-Z][A-Z0-9-]{1,9})\s*[（(]([A-Za-z][A-Za-z0-9\s-]{4,60}|[\u4e00-\u9fff]{2,18})[)）]")

FUNCTION_WORDS = {"of", "for", "and", "in", "on", "the", "a", "an", "to", "with", "by", "from", "via", "or", "at"}
URL_RE = re.compile(r"https?://\S+", re.I)
LATEX_CMD_ARG_RE = re.compile(
    r"\\(?:cite[a-zA-Z*]*|textcite|parencite|autocite|(?:eq|auto|c|C|page)?ref|label|begin|end|url|href|includegraphics)\s*(?:\[[^\]]*\]\s*)*\{[^}]*\}"
)
STAND_ACR_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Z]{3,8})(?![A-Za-z0-9_])")


def _extract_en_expansion(prefix: str, acr: str) -> str | None:
    words = prefix.strip().split()
    acr_letters = [c for c in acr if c.isalpha()]
    if len(acr_letters) < 2:
        return None
    first_char = acr_letters[0].lower()
    # Try window sizes from full prefix down to 1 word, preferring start matching first letter of ACR
    best: str | None = None
    for start in range(len(words)):
        cand_words = words[start:]
        # Split hyphenated parts to align letters
        tokens: list[str] = []
        for w in cand_words:
            tokens.extend([p for p in re.split(r"[-/]", w) if p])
        content = [t for t in tokens if t.lower() not in FUNCTION_WORDS]
        if len(content) < 2 and len(tokens) < 2:
            continue
        initials = {t[0].lower() for t in tokens if t}
        overlap = sum(1 for c in set(c.lower() for c in acr_letters) if c in initials)
        if cand_words[0][0].lower() == first_char and overlap >= min(2, len(set(acr_letters))):
            return " ".join(cand_words)
        if overlap >= max(2, len(set(acr_letters)) - 1) and best is None:
            best = " ".join(cand_words)
    return best


def extract_defined_acronyms(text: str) -> list[tuple[str, str, int]]:
    """Return list of (acronym, full_name, char_offset) for defined acronyms."""
    defs: list[tuple[str, str, int]] = []
    for m in ACR_ZH_RE.finditer(text):
        defs.append((m.group(2).strip(), m.group(1).strip(), m.start()))
    for m in ACR_EN_RE.finditer(text):
        acr = m.group(2).strip()
        exp = _extract_en_expansion(m.group(1), acr)
        if exp:
            defs.append((acr, exp, m.start()))
    for m in ACR_REV_RE.finditer(text):
        acr = m.group(1).strip()
        full = m.group(2).strip()
        if len(full.split()) >= 2 or re.search(r"[\u4e00-\u9fff]{2,}", full):
            defs.append((acr, full, m.start()))
    return defs


def _clean_for_acronym_scan(text: str) -> str:
    cleaned = URL_RE.sub(" ", text)
    cleaned = LATEX_CMD_ARG_RE.sub(" ", cleaned)
    return cleaned


def find_undefined_acronyms(text: str, glossary: list[dict[str, Any]] | None = None) -> list[str]:
    """Identify standalone uppercase acronyms lacking a Full Name (ACR) definition."""
    cleaned = _clean_for_acronym_scan(text)
    defined = {acr for acr, _, _ in extract_defined_acronyms(cleaned)}
    if glossary:
        for g in glossary:
            if isinstance(g, dict) and g.get("acronym"):
                defined.add(str(g["acronym"]).strip())
    used = set(STAND_ACR_RE.findall(cleaned))
    undefined: list[str] = []
    for acr in sorted(used):
        if acr in KNOWN_ACRS or acr in HEADING_ALLCAPS_STOPWORDS or acr in defined:
            continue
        if ROMAN_NUMERAL_RE.match(acr):
            continue
        undefined.append(acr)
    return undefined


def find_used_before_defined_acronyms(text: str) -> list[str]:
    """Detect non-universal acronyms that appear standalone before their first definition."""
    cleaned = _clean_for_acronym_scan(text)
    first_def_pos: dict[str, int] = {}
    for acr, _, pos in extract_defined_acronyms(cleaned):
        if acr not in first_def_pos or pos < first_def_pos[acr]:
            first_def_pos[acr] = pos

    late_defs: list[str] = []
    for m in STAND_ACR_RE.finditer(cleaned):
        acr = m.group(1)
        if acr in KNOWN_ACRS or acr in HEADING_ALLCAPS_STOPWORDS or ROMAN_NUMERAL_RE.match(acr):
            continue
        if acr in first_def_pos and m.start() < first_def_pos[acr]:
            # Ensure this occurrence isn't inside the definition itself
            if not (first_def_pos[acr] <= m.start() <= first_def_pos[acr] + 80):
                if acr not in late_defs:
                    late_defs.append(acr)
    return late_defs


# ---------------------------------------------------------------------------
# Structure-Preserving Paragraph Assembly
# ---------------------------------------------------------------------------

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")


def assemble_polished_text(edits: list[dict[str, Any]], sentences_meta: list[dict[str, Any]] | None = None) -> str:
    """Reassemble revised sentences preserving paragraph boundaries and CJK/EN spacing."""
    if not edits:
        return ""
    para_lookup: dict[str, int] = {}
    if sentences_meta:
        for s in sentences_meta:
            if isinstance(s, dict) and s.get("sent_id") and s.get("paragraph") is not None:
                para_lookup[str(s["sent_id"])] = int(s["paragraph"])

    blocks: list[list[str]] = []
    prev_para: int | None = None
    for idx, ed in enumerate(edits):
        rev = str(ed.get("revised", "")).strip()
        if not rev:
            continue
        sid = str(ed.get("sent_id", ""))
        p_id = ed.get("paragraph")
        if p_id is None:
            p_id = para_lookup.get(sid)
        if p_id is None:
            # Fallback: each edit is its own line if no paragraph metadata exists
            p_id = idx + 1
        p_int = int(p_id)
        if prev_para is None or p_int != prev_para:
            blocks.append([rev])
            prev_para = p_int
        else:
            blocks[-1].append(rev)

    rendered_blocks: list[str] = []
    for sents in blocks:
        buf = sents[0]
        for nxt in sents[1:]:
            if buf and nxt and CJK_CHAR_RE.match(buf[-1]) and CJK_CHAR_RE.match(nxt[0]):
                buf += nxt
            else:
                buf += " " + nxt
        rendered_blocks.append(buf)
    return "\n\n".join(rendered_blocks)


# ---------------------------------------------------------------------------
# Register Profiles, Quantifiers, Conditions, Term Matching & Edit Metrics
# ---------------------------------------------------------------------------

REGISTER_PROFILES: dict[str, dict[str, Any]] = {
    "journal_article": {
        "tone": "Objective third-person or restrained first-person plural ('we'); formal peer-reviewed register.",
        "rules": [
            "Avoid informal contractions (e.g., expand don't/can't to do not/cannot).",
            "Remove promotional hype (revolutionary, groundbreaking, first ever) and exclamation marks.",
            "Preserve hedging strength, correlation vs. causation, SI units, and exact data.",
            "Unify US or UK spelling, hyphenation, and acronym definitions across all sections.",
        ],
        "check_contractions": True,
        "check_promo_hype": True,
        "check_exclamation": True,
    },
    "thesis": {
        "tone": "Formal, pedagogical, and explicit in section signposting and term definitions.",
        "rules": [
            "Avoid informal contractions, promotional hype, and exclamation marks.",
            "Define domain acronyms on first appearance as Full Name (ACR).",
            "Maintain consistent terminology and section cross-references across chapters.",
        ],
        "check_contractions": True,
        "check_promo_hype": True,
        "check_exclamation": True,
    },
    "grant_proposal": {
        "tone": "Clear, milestone-oriented, and persuasive without unsupported certainty guarantees.",
        "rules": [
            "Avoid informal contractions and exclamation marks.",
            "Frame feasibility with grounded language (aims to, is expected to, preliminary results suggest).",
            "Eliminate Chinglish filler openings and heavy nominalizations.",
        ],
        "check_contractions": True,
        "check_promo_hype": False,
        "check_exclamation": True,
    },
    "rebuttal": {
        "tone": "Polite, constructive, non-defensive, and evidence-first point-by-point response.",
        "rules": [
            "Avoid contractions and exclamation marks; maintain respectful scholarly tone.",
            "Anchor every revision claim to exact sections, tables, figures, or page numbers.",
            "Do not alter underlying numbers, units, or experimental claims while responding.",
        ],
        "check_contractions": True,
        "check_promo_hype": True,
        "check_exclamation": True,
    },
    "abstract": {
        "tone": "High-density structured summary (Context -> Gap -> Method -> Quantitative Result -> Scope).",
        "rules": [
            "Avoid contractions, promotional hype, exclamation marks, and meta-fillers ('In this paper').",
            "Respect target word_limit when specified without dropping quantitative results.",
            "Define any non-universal acronym used inside the abstract.",
        ],
        "check_contractions": True,
        "check_promo_hype": True,
        "check_exclamation": True,
    },
}

NON_UNIVERSAL_IDIOM_RE = re.compile(
    r"\b(?:above\s+all|first\s+of\s+all|at\s+all|after\s+all|not\s+all|in\s+all\s+likelihood)\b|"
    r"完全平方|完全图|完全二叉树",
    re.I,
)
WEAK_QUANT_RE = re.compile(
    r"\b(?:some|several|many|most|few|certain|partial|partially|minority\s+of|majority\s+of|subset\s+of|often|sometimes|occasionally)\b|"
    r"部分|若干|少数|多数|大多数|一些|某些|有时|局部",
    re.I,
)
UNIVERSAL_QUANT_RE = re.compile(
    r"\b(?:all|every|always|entirely|completely|universally|without\s+exception)\b|"
    r"所有|全部|一切|完全|普遍|无一例外|总是|始终",
    re.I,
)

STRONG_COND_RE = re.compile(
    r"\b(?:if|unless|provided\s+that|assuming(?:\s+that)?|subject\s+to|in\s+the\s+case\s+of|"
    r"under\s+(?:the\s+)?(?:condition|conditions|assumption|assumptions|regime|regimes|setting|settings|high|low|ambient|room|cryogenic|acidic|alkaline|\d))\b|"
    r"如果|倘若|若(?!干)|除非|假定|假设|只要|在[^，。；,.]{1,24}(?:条件下|前提下|情况下|环境中|范围内|温度下|压力下)",
    re.I,
)
SOFT_COND_RE = re.compile(
    r"\b(?:when|whenever|where|given\s+that|provided)\b|当[^，。；,.]{1,24}时",
    re.I,
)

EDIT_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]|[^\sA-Za-z0-9_\u4e00-\u9fff]")

CONTRACTION_RE = re.compile(
    r"\b(?:don't|doesn't|didn't|can't|won't|isn't|aren't|wasn't|weren't|"
    r"haven't|hasn't|hadn't|it's|that's|we're|they're|you're|I'm|we've|they've)\b",
    re.I,
)
PROMO_HYPE_RE = re.compile(
    r"\b(?:revolutionary|groundbreaking|unprecedented|first\s+ever|best\s+ever|game[- ]changing)\b|"
    r"全球首次|史无前例|极其惊人",
    re.I,
)


def has_weak_quantifier(text: str) -> bool:
    cleaned = NON_UNIVERSAL_IDIOM_RE.sub(" __IDIOM__ ", text)
    return bool(WEAK_QUANT_RE.search(cleaned))


def has_universal_quantifier(text: str) -> bool:
    cleaned = NON_UNIVERSAL_IDIOM_RE.sub(" __IDIOM__ ", text)
    return bool(UNIVERSAL_QUANT_RE.search(cleaned))


def analyze_condition(text: str) -> tuple[bool, bool]:
    """Return (has_strong_condition, has_any_condition)."""
    has_strong = bool(STRONG_COND_RE.search(text))
    has_any = has_strong or bool(SOFT_COND_RE.search(text))
    return has_strong, has_any


def term_present(text: str, term: str, case_sensitive: bool = False) -> bool:
    """Check whether term occurs as a whole token (ASCII) or substring (CJK)."""
    t = term.strip()
    if not t:
        return False
    if re.search(r"[\u4e00-\u9fff]", t):
        return t in text
    flags = 0 if case_sensitive else re.I
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(t)}(?![A-Za-z0-9_])", text, flags=flags))


def compute_edit_metrics(orig: str, rev: str) -> dict[str, Any]:
    """Compute token-level similarity, change ratio, and compact inline diff via SequenceMatcher."""
    orig_toks = EDIT_TOKEN_RE.findall(orig)
    rev_toks = EDIT_TOKEN_RE.findall(rev)
    if not orig_toks and not rev_toks:
        return {"similarity": 1.0, "change_ratio": 0.0, "orig_tokens": 0, "inline_diff": ""}

    sm = difflib.SequenceMatcher(None, orig_toks, rev_toks) if difflib is not None else None
    if sm is None:
        ratio = 1.0 if orig_toks == rev_toks else 0.0
        return {"similarity": ratio, "change_ratio": round(1.0 - ratio, 4), "orig_tokens": len(orig_toks), "inline_diff": ""}
    ratio = sm.ratio()
    diff_parts: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        old_s = " ".join(orig_toks[i1:i2])
        new_s = " ".join(rev_toks[j1:j2])
        if tag == "replace":
            diff_parts.append(f"[-{old_s} +{new_s}]")
        elif tag == "delete":
            diff_parts.append(f"[-{old_s}]")
        elif tag == "insert":
            diff_parts.append(f"[+{new_s}]")

    inline_diff = " ".join(diff_parts)
    if len(inline_diff) > 240:
        inline_diff = inline_diff[:237] + "..."
    return {
        "similarity": round(ratio, 4),
        "change_ratio": round(1.0 - ratio, 4),
        "orig_tokens": len(orig_toks),
        "inline_diff": inline_diff,
    }


def count_academic_words(text: str) -> int:
    """Count English word tokens plus individual CJK characters."""
    en_words = len(re.findall(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*", text))
    zh_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return en_words + zh_chars

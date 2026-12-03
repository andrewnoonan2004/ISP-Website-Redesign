"""Generate canonical allow-listed social navigation targets and clearly labeled demo data."""
from __future__ import annotations

import json
from pathlib import Path
import re

from render_courses import load_courses, slugify_code
from render_people import load_people

ROOT = Path(__file__).resolve().parents[1]

CORE_PAGES = {
    'index': 'Home',
    'about': 'About ISP',
    'academics': 'Academics & Degree Requirements',
    'ms': 'Master of Science (30 credits)',
    'phd': 'Doctor of Philosophy (72 credits)',
    'courses': 'Courses & Prerequisites (2026–2027)',
    'funding': 'Scholarships, Fellowships & Funding',
    'admissions': 'Admissions',
    'people': 'Faculty Explorer',
    'research': 'Research Areas',
    'events': 'Events & ISP Forums',
    'news': 'ISP News',
    'resources': 'Student Resources & Advising Guides',
    'search': 'Site Search',
}

TOPIC_CROSSLINKS = {
    'AI and law': {
        'slug': 'ai-and-law',
        'research_group_url': 'research--artificial-intelligence-and-law-group.html',
        'research_group_title': 'Artificial Intelligence and Law Group',
        'courses_query': 'Legal',
    },
    'Computer vision': {
        'slug': 'computer-vision',
        'research_group_url': 'research--computer-vision-group.html',
        'research_group_title': 'Computer Vision Group',
        'courses_query': 'Vision',
    },
    'Health and biomedicine': {
        'slug': 'health-and-biomedicine',
        'research_group_url': 'research--biomedical-informatics-group.html',
        'research_group_title': 'Biomedical Informatics Group',
        'courses_query': 'Biomedical',
    },
    'Human-computer interaction': {
        'slug': 'human-computer-interaction',
        'research_group_url': 'research--intelligent-tutoring-systems-and-educational-technology-group.html',
        'research_group_title': 'Intelligent Tutoring Systems & Educational Technology Group',
        'courses_query': 'Interactive',
    },
    'Language and information retrieval': {
        'slug': 'language-and-information-retrieval',
        'research_group_url': 'research--natural-language-processing-and-information-retreival-group.html',
        'research_group_title': 'Natural Language Processing & Information Retrieval Group',
        'courses_query': 'Language',
    },
    'Learning and education': {
        'slug': 'learning-and-education',
        'research_group_url': 'research--intelligent-tutoring-systems-and-educational-technology-group.html',
        'research_group_title': 'Intelligent Tutoring Systems & Educational Technology Group',
        'courses_query': 'ISSP 2130',
    },
    'Machine learning and reasoning': {
        'slug': 'machine-learning-and-reasoning',
        'research_group_url': 'research--machine-learning-and-decision-making-group.html',
        'research_group_title': 'Machine Learning & Decision Making Group',
        'courses_query': 'Machine Learning',
    },
    'Recommender systems': {
        'slug': 'recommender-systems',
        'research_group_url': 'research--ai-and-society-group.html',
        'research_group_title': 'AI and Society Group',
        'courses_query': 'Information Storage',
    },
    'Security and privacy': {
        'slug': 'security-and-privacy',
        'research_group_url': 'research--ai-and-society-group.html',
        'research_group_title': 'AI and Society Group',
        'courses_query': 'Ethics',
    },
    'Social computing': {
        'slug': 'social-computing',
        'research_group_url': 'research--ai-and-society-group.html',
        'research_group_title': 'AI and Society Group',
        'courses_query': 'Network Science',
    },
}

FUNDING_SECTIONS = {
    'phd-funding': ('PhD Fellowships, GSR Assistantships & Training Grants', 'funding.html#phd-funding'),
    'ms-funding': ('MS Scholarships, Pitt2Pitt ($7,500/yr) & PittFund$Me', 'funding.html#ms-funding'),
    'travel-grants': ('ISP Student Conference Travel Grants ($750–$1,000/yr)', 'funding.html#travel-grants'),
    'external-and-university-aid': ('External Fellowships & Official Pitt Funding Portals', 'funding.html#external-and-university-aid'),
}

ALLOWED_QUERIES = [
    'ISSP 2071',
    'ISSP 2170',
    'ISSP 2180',
    'ISSP 2078',
    'ISSP 2083',
    'ISSP 2016',
    'ISSP 2020',
    'ISSP 2030',
    'ISSP 2125',
    'ISSP 2185',
    'ISSP 2419',
    'ISSP 2756',
    'INFSCI 2440',
    'INFSCI 2595',
    'INFSCI 2591',
    'BIOST 2142',
    'Pitt2Pitt',
    'permission number',
    'advising hold',
    'travel grant',
    'PhD fellowships',
    'GSR assistantship',
    '30 credits',
    '72 credits',
    'prerequisites',
    'PeopleSoft',
    'AAR',
    'PCHE cross-registration',
    'AI',
    'NLP',
    'ML',
    'Computer Vision',
    'HCI',
    'Biomedical Informatics',
    'Brusilovsky',
    'Litman',
    'Ashley',
    'Hauskrecht',
    'Kovashka',
    'preliminary exam',
]


def _extract_resource_guides() -> dict[str, tuple[str, str]]:
    text = (ROOT / 'src/pages/resources.html').read_text()
    guides: dict[str, tuple[str, str]] = {}
    for gid, title in re.findall(r'<details\s+id="([^"]+)"[^>]*><summary>(.*?)</summary>', text, re.S):
        clean_title = re.sub(r'<[^>]+>', '', title).strip()
        guides[gid] = (clean_title, f'resources.html#{gid}')
    return guides


def build_social_targets() -> dict:
    targets: dict[str, dict] = {}

    for slug, title in CORE_PAGES.items():
        targets[f'page:{slug}'] = {
            'id': f'page:{slug}',
            'kind': 'page',
            'page': slug,
            'title': title,
            'url': f'{slug}.html',
        }

    for course in load_courses():
        cslug = slugify_code(course['code'])
        tid = f'course:{cslug}'
        targets[tid] = {
            'id': tid,
            'kind': 'course',
            'page': 'courses',
            'code': course['code'],
            'title': f'{course["code"]}: {course["title"]}',
            'url': f'courses.html#course-{cslug}',
            'programs': course['programs'],
            'tracks': course['tracks'],
            'group': course['group'],
        }

    for person in load_people():
        slug = person['slug']
        tid = f'person:{slug}'
        targets[tid] = {
            'id': tid,
            'kind': 'person',
            'page': 'people',
            'title': person['name'],
            'url': f'people.html#person-{slug}',
            'categories': person['categories'],
            'topics': person['topics'],
        }

    for topic_name, meta in TOPIC_CROSSLINKS.items():
        tslug = meta['slug']
        tid = f'topic:{tslug}'
        targets[tid] = {
            'id': tid,
            'kind': 'topic',
            'page': 'people',
            'title': topic_name,
            'url': f'people.html?topic={topic_name.replace(" ", "%20")}',
            'research_group_url': meta['research_group_url'],
            'research_group_title': meta['research_group_title'],
            'courses_query': meta['courses_query'],
        }

    for gid, (gtitle, gurl) in _extract_resource_guides().items():
        tid = f'guide:{gid}'
        targets[tid] = {
            'id': tid,
            'kind': 'guide',
            'page': 'resources',
            'title': gtitle,
            'url': gurl,
        }

    for fid, (ftitle, furl) in FUNDING_SECTIONS.items():
        tid = f'funding:{fid}'
        targets[tid] = {
            'id': tid,
            'kind': 'funding',
            'page': 'funding',
            'title': ftitle,
            'url': furl,
        }

    return {
        'version': 1,
        'targets': targets,
        'topic_crosslinks': TOPIC_CROSSLINKS,
        'allowed_queries': ALLOWED_QUERIES,
    }


def _demo_item(views: int, saves: int, helpful: int, level: str, label: str, active_cohort: str) -> dict:
    return {
        'views': views,
        'saves': saves,
        'helpful': helpful,
        'score': views + saves * 2 + helpful * 2,
        'level': level,
        'label': label,
        'cohort_hint': active_cohort,
    }


def build_social_demo() -> dict:
    """Build clearly labeled simulated pilot data referencing only valid targets and verified guidance."""
    cohorts = {
        'all': {
            'items': {
                'guide:registration': _demo_item(38, 14, 19, 'high', 'High peer activity (simulated)', 'all'),
                'guide:permissions': _demo_item(31, 11, 15, 'high', 'High peer activity (simulated)', 'all'),
                'guide:travel-grants': _demo_item(24, 12, 14, 'medium', 'Active this month (simulated)', 'all'),
                'guide:aar': _demo_item(18, 6, 9, 'medium', 'Active this month (simulated)', 'all'),
                'guide:pche': _demo_item(14, 5, 7, 'low', 'Growing interest (simulated)', 'all'),
                'course:infsci-2440': _demo_item(42, 18, 12, 'high', 'Frequently explored (simulated)', 'all'),
                'course:issp-2071': _demo_item(35, 16, 11, 'high', '2026–2027 core highlight (simulated)', 'all'),
                'course:infsci-2595': _demo_item(33, 15, 10, 'high', 'Frequently explored (simulated)', 'all'),
                'course:issp-2078': _demo_item(29, 14, 9, 'medium', 'New 2026–2027 elective (simulated)', 'all'),
                'course:issp-2170': _demo_item(25, 11, 8, 'medium', 'Active course (simulated)', 'all'),
                'course:issp-2180': _demo_item(21, 9, 6, 'medium', 'Check enrollment plan (simulated)', 'all'),
                'course:biost-2142': _demo_item(19, 8, 7, 'medium', 'Updated stats theory (simulated)', 'all'),
                'course:issp-2083': _demo_item(17, 8, 6, 'low', 'BMI core path (simulated)', 'all'),
                'person:peter-brusilovsky': _demo_item(34, 14, 0, 'high', 'Frequently viewed (simulated)', 'all'),
                'person:diane-litman': _demo_item(29, 13, 0, 'high', 'Frequently viewed (simulated)', 'all'),
                'person:milos-hauskrecht': _demo_item(23, 10, 0, 'medium', 'Active faculty profile (simulated)', 'all'),
                'person:adriana-kovashka': _demo_item(20, 9, 0, 'medium', 'Active faculty profile (simulated)', 'all'),
                'person:kevin-ashley': _demo_item(18, 8, 0, 'medium', 'Active faculty profile (simulated)', 'all'),
                'person:yanshan-wang': _demo_item(17, 7, 0, 'low', 'Active faculty profile (simulated)', 'all'),
                'topic:machine-learning-and-reasoning': _demo_item(36, 0, 0, 'high', 'Popular topic (simulated)', 'all'),
                'topic:language-and-information-retrieval': _demo_item(30, 0, 0, 'high', 'Popular topic (simulated)', 'all'),
                'topic:health-and-biomedicine': _demo_item(24, 0, 0, 'medium', 'Active topic (simulated)', 'all'),
                'topic:human-computer-interaction': _demo_item(19, 0, 0, 'medium', 'Active topic (simulated)', 'all'),
                'topic:computer-vision': _demo_item(16, 0, 0, 'low', 'Active topic (simulated)', 'all'),
                'funding:phd-funding': _demo_item(31, 13, 15, 'high', 'High peer interest (simulated)', 'all'),
                'funding:ms-funding': _demo_item(28, 12, 14, 'high', 'High peer interest (simulated)', 'all'),
                'funding:travel-grants': _demo_item(22, 11, 12, 'medium', 'Active this term (simulated)', 'all'),
                'funding:external-and-university-aid': _demo_item(14, 5, 7, 'low', 'Useful reference (simulated)', 'all'),
            },
            'co_navigation': {
                'index': [
                    {'target_id': 'page:academics', 'label': 'Academics & Degree Requirements (MS 30 cr. / PhD 72 cr.)', 'url': 'academics.html#requirements', 'count': 28},
                    {'target_id': 'page:courses', 'label': '2026–2027 Courses & Prerequisites Explorer', 'url': 'courses.html', 'count': 24},
                    {'target_id': 'page:funding', 'label': 'Scholarships, Fellowships & Travel Grants', 'url': 'funding.html', 'count': 21},
                ],
                'academics': [
                    {'target_id': 'page:courses', 'label': 'Filter all 47 courses & verified prerequisites', 'url': 'courses.html', 'count': 26},
                    {'target_id': 'page:ms', 'label': 'MS 30-credit track tables & project requirements', 'url': 'ms.html#requirements', 'count': 19},
                    {'target_id': 'page:phd', 'label': 'PhD 72-credit milestones & core sequence', 'url': 'phd.html#requirements', 'count': 17},
                ],
                'ms': [
                    {'target_id': 'page:courses', 'label': 'Filter MS courses & check PeopleSoft verification steps', 'url': 'courses.html?degree=MS', 'count': 22},
                    {'target_id': 'funding:ms-funding', 'label': 'MS scholarships & Pitt2Pitt (up to $7,500/yr)', 'url': 'funding.html#ms-funding', 'count': 18},
                    {'target_id': 'guide:registration', 'label': 'How to lift your term advising hold', 'url': 'resources.html#registration', 'count': 14},
                ],
                'phd': [
                    {'target_id': 'page:people', 'label': 'Explore ISP faculty advisors by AI research topic', 'url': 'people.html', 'count': 24},
                    {'target_id': 'funding:phd-funding', 'label': 'PhD fellowships & GSR assistantships', 'url': 'funding.html#phd-funding', 'count': 20},
                    {'target_id': 'page:courses', 'label': '2026–2027 PhD core & 3000-level seminars', 'url': 'courses.html?degree=PhD', 'count': 16},
                ],
                'courses': [
                    {'target_id': 'guide:permissions', 'label': 'Request a course permission number (SCI & outside SCI)', 'url': 'resources.html#permissions', 'count': 25},
                    {'target_id': 'guide:registration', 'label': 'Lift your advising hold with Heidi Davis', 'url': 'resources.html#registration', 'count': 21},
                    {'target_id': 'page:academics', 'label': 'Compare MS & PhD requirement counts', 'url': 'academics.html#requirements', 'count': 15},
                ],
                'funding': [
                    {'target_id': 'page:admissions', 'label': 'Admissions steps & January 15 priority note', 'url': 'admissions.html', 'count': 21},
                    {'target_id': 'page:people', 'label': 'Find potential GSR faculty PIs in Faculty Explorer', 'url': 'people.html', 'count': 18},
                    {'target_id': 'guide:travel-grants', 'label': 'Apply 1 month prior for $750–$1,000 travel grant', 'url': 'resources.html#travel-grants', 'count': 15},
                ],
                'people': [
                    {'target_id': 'page:research', 'label': 'Browse ISP research groups & centers', 'url': 'research.html', 'count': 19},
                    {'target_id': 'page:courses', 'label': 'Explore 2026–2027 courses in AI, NLP, ML & CV', 'url': 'courses.html', 'count': 16},
                    {'target_id': 'page:admissions', 'label': 'Plan your PhD or MS application', 'url': 'admissions.html', 'count': 13},
                ],
                'resources': [
                    {'target_id': 'page:courses', 'label': 'Check live SCI schedules & permission routes', 'url': 'courses.html', 'count': 22},
                    {'target_id': 'funding:travel-grants', 'label': 'Review full ISP Student Travel Grant details', 'url': 'funding.html#travel-grants', 'count': 17},
                    {'target_id': 'page:academics', 'label': 'Confirm MS & PhD requirement rules', 'url': 'academics.html#requirements', 'count': 12},
                ],
                'admissions': [
                    {'target_id': 'page:funding', 'label': 'Review PhD fellowships & Pitt2Pitt MS scholarships', 'url': 'funding.html', 'count': 23},
                    {'target_id': 'page:people', 'label': 'Identify faculty with shared research interests', 'url': 'people.html', 'count': 20},
                    {'target_id': 'page:academics', 'label': 'Check MS (30 cr.) vs. PhD (72 cr.) curriculum', 'url': 'academics.html#requirements', 'count': 16},
                ],
            },
            'trending_queries': [
                {'query': 'ISSP 2071', 'count': 26},
                {'query': 'permission number', 'count': 24},
                {'query': 'Pitt2Pitt', 'count': 21},
                {'query': 'travel grant', 'count': 18},
                {'query': 'AI', 'count': 16},
                {'query': 'advising hold', 'count': 14},
            ],
        },
        'prospective': {
            'items': {
                'funding:phd-funding': _demo_item(24, 10, 11, 'high', 'Top prospective PhD check (simulated)', 'prospective'),
                'funding:ms-funding': _demo_item(22, 9, 10, 'high', 'Top prospective MS check (simulated)', 'prospective'),
                'person:diane-litman': _demo_item(21, 9, 0, 'high', 'Viewed by prospective applicants (simulated)', 'prospective'),
                'person:peter-brusilovsky': _demo_item(20, 8, 0, 'high', 'Viewed by prospective applicants (simulated)', 'prospective'),
                'topic:machine-learning-and-reasoning': _demo_item(25, 0, 0, 'high', 'Popular applicant area (simulated)', 'prospective'),
                'topic:language-and-information-retrieval': _demo_item(19, 0, 0, 'medium', 'Active applicant area (simulated)', 'prospective'),
            },
            'co_navigation': {
                'index': [
                    {'target_id': 'page:admissions', 'label': 'Admissions steps & SCI application portal', 'url': 'admissions.html', 'count': 19},
                    {'target_id': 'page:funding', 'label': 'PhD automatic fellowships & Pitt2Pitt ($7,500/yr)', 'url': 'funding.html', 'count': 18},
                    {'target_id': 'page:people', 'label': 'Find prospective faculty advisors by AI topic', 'url': 'people.html', 'count': 16},
                ],
            },
            'trending_queries': [
                {'query': 'Pitt2Pitt', 'count': 19},
                {'query': 'PhD fellowships', 'count': 17},
                {'query': 'AI', 'count': 15},
                {'query': '30 credits', 'count': 12},
                {'query': '72 credits', 'count': 11},
            ],
        },
        'ms': {
            'items': {
                'guide:registration': _demo_item(29, 11, 14, 'high', 'Most used by MS students (simulated)', 'ms'),
                'guide:permissions': _demo_item(26, 9, 12, 'high', 'Most used by MS students (simulated)', 'ms'),
                'course:infsci-2440': _demo_item(31, 14, 10, 'high', 'MS core priority (simulated)', 'ms'),
                'course:issp-2071': _demo_item(28, 13, 9, 'high', '2026–2027 MS core (simulated)', 'ms'),
                'course:biost-2142': _demo_item(17, 7, 6, 'medium', 'MS statistics theory (simulated)', 'ms'),
                'funding:ms-funding': _demo_item(21, 9, 10, 'high', 'MS scholarships & Pitt2Pitt (simulated)', 'ms'),
            },
            'co_navigation': {
                'ms': [
                    {'target_id': 'page:courses', 'label': 'Filter MS Core & Theory courses (30 credits)', 'url': 'courses.html?degree=MS', 'count': 20},
                    {'target_id': 'guide:registration', 'label': 'Lift your term advising hold before enrolling', 'url': 'resources.html#registration', 'count': 16},
                    {'target_id': 'funding:ms-funding', 'label': 'Review Pitt2Pitt & SCI graduate scholarships', 'url': 'funding.html#ms-funding', 'count': 13},
                ],
            },
            'trending_queries': [
                {'query': 'ISSP 2071', 'count': 21},
                {'query': 'permission number', 'count': 18},
                {'query': 'advising hold', 'count': 15},
                {'query': 'Pitt2Pitt', 'count': 14},
                {'query': 'BIOST 2142', 'count': 11},
            ],
        },
        'phd': {
            'items': {
                'course:issp-2078': _demo_item(22, 11, 7, 'high', 'PhD elective focus (simulated)', 'phd'),
                'course:issp-2170': _demo_item(20, 9, 6, 'medium', 'PhD core option (simulated)', 'phd'),
                'guide:travel-grants': _demo_item(19, 10, 11, 'high', 'PhD conference travel (simulated)', 'phd'),
                'guide:pche': _demo_item(12, 4, 5, 'low', 'CMU/PCHE cross-registration (simulated)', 'phd'),
                'funding:phd-funding': _demo_item(23, 9, 11, 'high', 'Fellowships & GSRs (simulated)', 'phd'),
                'funding:travel-grants': _demo_item(18, 8, 9, 'medium', '$750–$1,000 conference grant (simulated)', 'phd'),
            },
            'co_navigation': {
                'phd': [
                    {'target_id': 'page:courses', 'label': 'PhD 2026–2027 seminars & electives', 'url': 'courses.html?degree=PhD', 'count': 17},
                    {'target_id': 'funding:travel-grants', 'label': 'Apply for $750–$1,000 conference travel support', 'url': 'funding.html#travel-grants', 'count': 15},
                    {'target_id': 'guide:pche', 'label': 'PCHE cross-registration steps (CMU & regional)', 'url': 'resources.html#pche', 'count': 10},
                ],
            },
            'trending_queries': [
                {'query': 'travel grant', 'count': 17},
                {'query': 'preliminary exam', 'count': 14},
                {'query': 'PCHE cross-registration', 'count': 12},
                {'query': 'ISSP 2078', 'count': 11},
                {'query': 'GSR assistantship', 'count': 10},
            ],
        },
        'researcher': {
            'items': {
                'topic:health-and-biomedicine': _demo_item(21, 0, 0, 'high', 'Active collaboration area (simulated)', 'researcher'),
                'topic:machine-learning-and-reasoning': _demo_item(20, 0, 0, 'high', 'Active collaboration area (simulated)', 'researcher'),
                'person:yanshan-wang': _demo_item(16, 6, 0, 'medium', 'Biomedical AI collaboration (simulated)', 'researcher'),
                'person:milos-hauskrecht': _demo_item(18, 7, 0, 'medium', 'ML & clinical AI (simulated)', 'researcher'),
            },
            'co_navigation': {
                'people': [
                    {'target_id': 'page:research', 'label': 'Review all 8 ISP research groups & centers', 'url': 'research.html', 'count': 15},
                    {'target_id': 'page:events', 'label': 'Join Friday ISP Forums in 5317 Sennott Square', 'url': 'events.html#forums', 'count': 12},
                    {'target_id': 'page:about', 'label': 'Connect with program leadership & secondary appointments', 'url': 'about.html#leadership', 'count': 9},
                ],
            },
            'trending_queries': [
                {'query': 'Biomedical Informatics', 'count': 14},
                {'query': 'NLP', 'count': 12},
                {'query': 'Computer Vision', 'count': 10},
                {'query': 'AI', 'count': 9},
            ],
        },
    }

    flag_alerts = {
        'course:issp-2180': {
            'target_id': 'course:issp-2180',
            'count': 3,
            'status': 'confirmed',
            'reason_summary': 'PeopleSoft PLAN rule verification flagged (check MS vs. PhD eligibility)',
            'admin_note': 'Simulated pilot note: check live PeopleSoft plan rule for ISSP 2180 / CS 2770 (matches TODO: confirm in 2026–2027 catalog).',
            'is_demo': True,
        },
        'course:issp-2071': {
            'target_id': 'course:issp-2071',
            'count': 2,
            'status': 'open',
            'reason_summary': 'Prerequisite & live term check requested',
            'admin_note': 'Simulated pilot note: verify prerequisites and open term sections on courses.sci.pitt.edu.',
            'is_demo': True,
        },
    }

    peer_tips = [
        {
            'id': 'demo-tip-reg',
            'target_id': 'page:resources',
            'cohort': 'ms',
            'author_role': 'Current MS student (simulated sample)',
            'body': 'Remember that advising holds repeat every term: send your advisor-approved schedule to Heidi Davis (hld46@pitt.edu) with your advisor CC’d before your enrollment window opens.',
            'is_demo': True,
        },
        {
            'id': 'demo-tip-perm',
            'target_id': 'page:courses',
            'cohort': 'all',
            'author_role': 'Current PhD student (simulated sample)',
            'body': 'Before submitting an SCI permission number request, include your 7-digit PeopleSoft ID, the 5-digit class number, and written instructor approval so SCI Records can process it cleanly.',
            'is_demo': True,
        },
        {
            'id': 'demo-tip-travel',
            'target_id': 'page:funding',
            'cohort': 'phd',
            'author_role': 'Current PhD student (simulated sample)',
            'body': 'Submit ISP Student Travel Grant requests ($750–$1,000/yr) to the ISP Director and Heidi Davis at least 1 month prior to the conference, and keep receipts for post-trip reimbursement with Bobbie Coyne.',
            'is_demo': True,
        },
        {
            'id': 'demo-tip-faculty',
            'target_id': 'page:people',
            'cohort': 'prospective',
            'author_role': 'Current PhD student (simulated sample)',
            'body': 'Use the Topic chips above and click matching Research Group or Course links to see both faculty advising areas and the graduate seminars they connect to.',
            'is_demo': True,
        },
    ]

    return {
        'version': 1,
        'is_demo': True,
        'notice': 'Simulated usability-pilot dataset for walkthrough evaluation. Interactions in Demo Mode are never written to the database.',
        'cohorts': cohorts,
        'flag_alerts': flag_alerts,
        'peer_tips': peer_tips,
    }


def write_social_assets() -> tuple[Path, Path]:
    targets_path = ROOT / 'assets/social-targets.json'
    demo_path = ROOT / 'assets/social-demo.json'
    targets_path.write_text(json.dumps(build_social_targets(), indent=2) + '\n')
    demo_path.write_text(json.dumps(build_social_demo(), indent=2) + '\n')
    return targets_path, demo_path


if __name__ == '__main__':
    t, d = write_social_assets()
    print(f'Wrote {t} and {d}')

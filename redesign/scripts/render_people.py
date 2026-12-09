"""Render the Faculty Explorer from the ISP directory and curated research-area facets."""
from pathlib import Path
import html
import json
import re

ROOT = Path(__file__).resolve().parents[1]
e = html.escape


def parse_role_and_affiliation(person):
    """Split concatenated role/department/school strings into (title, dept_line, school_line)."""
    role = (person.get('role') or '').strip()
    schools = list(person.get('schools') or [])
    departments = list(person.get('departments') or [])
    categories = set(person.get('categories') or [])
    is_faculty = 'Faculty' in categories
    is_emeriti = 'Emeriti faculty' in categories

    title = role
    dept_line = ''

    if is_faculty or is_emeriti:
        m_mid = re.match(
            r'^(.+?),\s*(Departments?\s+of\s+[A-Za-z &]+?)\s+(Leader,.*)$', role
        )
        if m_mid:
            title = f'{m_mid.group(1).strip()} · {m_mid.group(3).strip()}'
            dept_line = m_mid.group(2).strip()
        else:
            m_dept = re.match(r'^(.+?)(?:,\s*|\s+)(Departments?\s+of\s+.+)$', role)
            m_swanson = re.match(
                r'^(.+?)\s+Swanson School of Engineering,\s*(.+)$', role
            )
            m_shrs = re.match(r'^(.+?)\s+SHRS/(.+)$', role)
            m_school = re.match(
                r'^(.+?)(?:,\s*|\s+)((?:Dietrich\s+|Swanson\s+)?School\s+of\s+.+)$',
                role,
            )
            if m_dept:
                title, dept_line = m_dept.group(1).strip(), m_dept.group(2).strip()
            elif m_swanson:
                title, dept_line = (
                    m_swanson.group(1).strip(),
                    m_swanson.group(2).strip(),
                )
            elif m_shrs:
                title, dept_line = m_shrs.group(1).strip(), m_shrs.group(2).strip()
            elif m_school:
                title = m_school.group(1).strip()
                school_part = m_school.group(2).strip()
                if not any(s.lower() == school_part.lower() for s in schools):
                    dept_line = school_part
            else:
                for dept in departments:
                    pat = re.compile(
                        r'^(.+?)(?:,\s*|\s+)(' + re.escape(dept) + r')$', re.I
                    )
                    m_known = pat.match(role)
                    if m_known:
                        title, dept_line = (
                            m_known.group(1).strip(),
                            m_known.group(2).strip(),
                        )
                        break

        if not dept_line and departments:
            school_joined = ' '.join(schools).lower()
            non_redundant = [
                d
                for d in departments
                if f'school of {d.lower()}' not in school_joined
            ]
            if non_redundant:
                dept_line = '; '.join(non_redundant)
    elif 'Alumni' in categories and ',' in role:
        first, rest = [part.strip() for part in role.split(',', 1)]
        if first and rest and not first.startswith('('):
            title, dept_line = first, rest

    school_line = '; '.join(schools) or (
        'School / department not listed' if is_faculty and not dept_line else ''
    )
    return title, dept_line, school_line


def load_people():
    people = json.loads((ROOT / 'src/people.json').read_text())
    facets = json.loads((ROOT / 'src/people-facets.json').read_text())['people']
    slugs = {person['slug'] for person in people}
    if set(facets) - slugs:
        raise ValueError('Browse labels must match an existing ISP person')
    for person in people:
        person = {**person, **facets.get(person['slug'], {})}
        for key in ('schools', 'departments', 'topics'):
            person.setdefault(key, [])
        yield person


def options(values, default):
    return '<option value="">' + e(default) + '</option>' + ''.join(
        f'<option value="{e(value)}">{e(value)}</option>' for value in values
    )


def render():
    people = list(load_people())
    cards = []
    for person in people:
        name, slug = person['name'], person['slug']
        image = (
            f'<img src="{e(person["image"])}" alt="{e(name)}" width="72" height="80" loading="lazy">'
            if person.get('image')
            else '<div class="portrait-missing" aria-hidden="true">No photo</div>'
        )
        links = [
            f'<a data-source-link href="{e(person["source"])}">ISP profile<span class="directory-sr"> for {e(name)}</span> ↗</a>'
        ]
        for key, label in [
            ('scholar', 'Google Scholar'),
            ('website', 'Personal website'),
            ('email', 'Email'),
        ]:
            if person.get(key):
                links.append(
                    f'<a href="{e(person[key])}">{label}<span class="directory-sr"> for {e(name)}</span> ↗</a>'
                )
        details = []
        preview = []
        if person['departments']:
            details.append(
                '<p><strong>Department / unit</strong><br>'
                + e('; '.join(person['departments']))
                + '</p>'
            )
            preview.append('Department')
        if person.get('interests'):
            details.append(
                f'<p><strong>Research interests</strong><br>{e(person["interests"])}</p>'
            )
            preview.append('Interests')
        if person.get('research_summary'):
            details.append(
                f'<p><strong>Research overview</strong><br>{e(person["research_summary"])}</p>'
            )
            if 'Interests' not in preview:
                preview.append('Research')
        if person.get('bio'):
            details.append(
                f'<p><strong>From the ISP profile</strong><br>{e(person["bio"])}</p>'
            )
            preview.append('Bio')
        sources = person.get('sources', [])
        if sources:
            source_links = ' · '.join(
                f'<a data-source-link href="{e(s["url"])}">{e(s["label"])} ↗</a>'
                for s in sources
            )
            details.append(
                f'<p class="person-sources"><strong>Information sources</strong><br>{source_links}</p>'
            )
        for key, label in [
            ('scholar', 'Scholar'),
            ('website', 'Website'),
            ('email', 'Email'),
        ]:
            if person.get(key):
                preview.append(label)
        if not preview:
            preview.append('ISP profile link')
        details.append('<div class="person-links">' + ''.join(links) + '</div>')
        topic_items = ''.join(
            f'<li><button type="button" class="topic-tag" data-topic="{e(topic)}" aria-label="Filter by research topic {e(topic)}">{e(topic)}</button></li>'
            for topic in person['topics']
        )
        is_faculty = 'Faculty' in person['categories']
        topics_markup = (
            f'<ul class="person-topics" aria-label="Research topics">{topic_items}</ul>'
            if topic_items
            else '<p class="person-unlisted">Research topics not listed</p>'
            if is_faculty
            else ''
        )
        title, dept_line, school_line = parse_role_and_affiliation(person)
        if title and title.startswith('('):
            title_markup = f'<p class="person-role">{e(title)}</p>'
        elif title:
            title_markup = f'<p class="person-title">{e(title)}</p>'
        else:
            title_markup = ''
        dept_html = f'<p class="person-dept">{e(dept_line)}</p>' if dept_line else ''
        school_html = f'<p class="person-school">{e(school_line)}</p>' if school_line else ''
        affiliation_markup = (
            f'<div class="person-affiliation">{dept_html}{school_html}</div>'
            if (dept_html or school_html)
            else ''
        )
        # Separate topic-search text (strictly excludes name & role so "Chair", "Haiyi", "Paine", "Lorraine" never leak into topic searches)
        topic_search_blob = ' '.join(
            person['topics']
            + [
                person.get('interests', ''),
                person.get('research_summary', ''),
                person.get('bio', ''),
            ]
        )
        full_search = ' '.join(
            [
                person.get(k, '')
                for k in ('name', 'role', 'interests', 'bio', 'research_summary')
            ]
            + person['schools']
            + person['departments']
            + person['topics']
        )
        attrs = {
            'categories': '|'.join(person['categories']),
            'schools': '|'.join(person['schools']),
            'topics': '|'.join(person['topics']),
            'topic-search': topic_search_blob,
            'search': full_search,
            'name': name,
            'sort-name': name.split()[-1] + ' ' + name,
        }
        data = ' '.join(f'data-{key}="{e(value)}"' for key, value in attrs.items())
        cards.append(
            f'''<article class="person-card" id="person-{e(slug)}" {data}>
<div class="person-overview">{image}<div><p class="person-category">{e(' · '.join(person['categories']))}</p>
<h3>{e(name)}</h3>{title_markup}</div></div>
{affiliation_markup}{topics_markup}
<details><summary><span>Profile and contacts<span class="directory-sr"> for {e(name)}</span><span class="summary-meta">Includes: {e(' · '.join(preview))}</span></span></summary>{''.join(details)}</details></article>'''
        )

    schools = sorted({school for person in people for school in person['schools']})
    topics = sorted({topic for person in people for topic in person['topics']})
    topic_counts = {
        t: sum(t in p['topics'] for p in people if 'Faculty' in p['categories'])
        for t in topics
    }
    categories = ['Faculty', 'Graduate students', 'Emeriti faculty', 'Staff', 'Alumni']
    cat_counts = {c: sum(c in p['categories'] for p in people) for c in categories}
    cat_options = f'<option value="">All people ({len(people)})</option>' + ''.join(
        f'<option value="{e(c)}">{e(c)} ({cat_counts[c]})</option>' for c in categories
    )
    scope_tabs_html = (
        ''.join(
            f'<button type="button" class="scope-tab" data-category="{e(c)}" aria-pressed="{"true" if c == "Faculty" else "false"}">{e(c)} ({cat_counts[c]})</button>'
            for c in categories
        )
        + f'<button type="button" class="scope-tab" data-category="" aria-pressed="false">All people ({len(people)})</button>'
    )
    topic_chips_html = (
        f'<button type="button" class="topic-chip" data-topic-chip="" aria-pressed="true">All research areas ({cat_counts["Faculty"]})</button>'
        + ''.join(
            f'<button type="button" class="topic-chip" data-topic-chip="{e(t)}" aria-pressed="false">{e(t)} ({topic_counts[t]})</button>'
            for t in topics
        )
    )

    return f'''<nav class="page-jumps wrap" aria-label="On this page"><span>On this page ↓</span><a href="#explorer-title">Search by name or topic</a><a href="#topic-chip-bar">Research topic filters ({len(topics)})</a><a href="#people-results">Faculty &amp; people directory ({len(people)})</a><a href="#directory-notes">About this information</a></nav>
<section class="section wrap people-directory" aria-labelledby="explorer-directory-heading">
<div class="scope-bar" id="explorer-title"><h2 id="explorer-directory-heading" class="directory-sr">Search faculty by partial name or research area</h2><div class="scope-tabs" role="group" aria-label="Directory scope">{scope_tabs_html}</div><div class="scope-filter"><label for="people-category">People type</label><select id="people-category" name="category">{cat_options}</select></div><div class="directory-status"><p id="people-count" role="status" aria-live="polite" aria-atomic="true">{len(people)} people in the directory</p><div class="directory-status-actions"><div class="directory-hidden-inline" id="people-hidden-banner" hidden><span id="people-hidden-text"></span><button type="button" class="show-all-pill" data-switch-category="">Show all {len(people)} people</button></div><a href="#directory-notes">About ↓</a></div></div></div>
<p id="people-feedback" hidden></p>
<div class="explorer-panel">
<form class="directory-controls" role="search" aria-label="Faculty Explorer search and filters">
<div class="directory-search"><label for="people-search">Search by name or research area</label><input type="search" id="people-search" name="q" placeholder="Try Brus, Lit, Kov, AI, NLP, ML, CV, HCI, or biomedicine" autocomplete="off"></div>
<div class="directory-backing-selects" hidden><label for="people-topic">Research topic category</label><select id="people-topic" name="topic" aria-describedby="people-filter-help">{options(topics, 'All topics')}</select></div>
<div><label for="people-school">Pitt school</label><select id="people-school" name="school" aria-describedby="people-filter-help">{options(schools, 'All schools')}<option value="unlisted">School not listed</option></select></div>
<div><label for="people-sort">Sort by name</label><select id="people-sort" name="sort"><option value="last">Last name A–Z</option><option value="first">First name A–Z</option></select></div>
<button type="button" id="people-reset">Reset all</button></form>
<div class="topic-chip-section" id="topic-chip-bar">
<span class="topic-chip-inline-label">Research areas:</span>
<div class="topic-chips" role="group" aria-label="Research topic filter chips">{topic_chips_html}</div>
<p class="topic-search-hint" hidden>Use the search box to find documented research interests for this people type.</p>
</div>
</div>
<p id="people-filter-help" class="directory-sr">Unified name and topic/research-area search works across all directory scopes. Curated topic chips and school filters highlight faculty appointments.</p>
<noscript><p>All profiles are listed below. Use your browser’s Find command to search for a name or research topic; profile details and links work without JavaScript.</p></noscript>
<div id="people-empty" hidden><p id="people-empty-message"><strong>No people match these filters.</strong> Check the spelling or remove a filter. Missing topic or school information does not mean a person has no expertise or affiliation.</p><button type="button" id="people-search-all" hidden>Show matching people across all directories</button><button type="button" id="people-clear-search">Clear search filters</button> <button type="button" id="people-empty-reset">Reset / Show all people</button></div>
<div class="people-grid" id="people-results">{''.join(cards)}</div>
<details id="directory-notes"><summary>About the Faculty Explorer information</summary><p>School and research-topic labels cover the faculty directory, while topic and research-area search also matches documented research interests across graduate students, emeriti faculty, and alumni. Topic labels summarize listed research interests; they are a browsing aid, not a complete research history. Unlisted fields do not mean a person has no affiliation or expertise.</p><p>Profiles come from the ISP directory, with selected additions from linked Pitt and faculty pages. The listed schools group departments and may not include every appointment. Check the linked sources and contact faculty about current research and advising availability.</p></details>
</section>'''

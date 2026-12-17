import json
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup
from django_scopes import scope

from eventyay.base.models import (
    Answer,
    QueuedMail,
    SpeakerProfile,
    Submission,
    SubmissionStates,
    SubmissionType,
    TalkQuestion,
    TalkQuestionRequired,
    TalkQuestionVariant,
    Team,
    User,
)


MAIL_RECIPIENTS_JS = Path(__file__).resolve().parents[2] / 'eventyay' / 'static' / 'orga' / 'js' / 'mail-recipients.js'


@pytest.fixture
def talk_team(organizer, user):
    team = Team.objects.create(
        organizer=organizer,
        name='Mail Editors',
        all_events=True,
        can_change_submissions=True,
    )
    team.members.add(user)
    return team


@pytest.fixture
def orga_client(client, user, talk_team, settings, allow_all_entitlements):
    settings.SITE_URL = 'https://testserver'
    settings.SITE_NETLOC = 'testserver'
    client.force_login(user)
    return client


@pytest.fixture
def mail_audience(event):
    speaker_a = User.objects.create_user(
        email='alice@example.com',
        password='speakerpwd1!',
        fullname='Alice Speaker',
    )
    speaker_b = User.objects.create_user(
        email='bob@example.com',
        password='speakerpwd1!',
        fullname='Bob Speaker',
    )
    with scope(event=event):
        SpeakerProfile.objects.create(user=speaker_a, event=event)
        SpeakerProfile.objects.create(user=speaker_b, event=event)
        sub_type = SubmissionType.objects.create(event=event, name='Talk')
        sub_a = Submission.objects.create(
            title='Lametta Deep Dive',
            event=event,
            submission_type=sub_type,
            abstract='Abstract A',
            content_locale='en',
            state=SubmissionStates.SUBMITTED,
        )
        sub_a.speakers.add(speaker_a)
        sub_b = Submission.objects.create(
            title='General Session',
            event=event,
            submission_type=sub_type,
            abstract='Abstract B',
            content_locale='en',
            state=SubmissionStates.SUBMITTED,
        )
        sub_b.speakers.add(speaker_b)
        question = TalkQuestion.objects.create(
            event=event,
            question='T-shirt size',
            variant=TalkQuestionVariant.STRING,
            target='submission',
            question_required=TalkQuestionRequired.OPTIONAL,
            position=1,
        )
        Answer.objects.create(answer='M', submission=sub_a, question=question)
    return {
        'speaker_a': speaker_a,
        'speaker_b': speaker_b,
        'sub_a': sub_a,
        'sub_b': sub_b,
        'question': question,
    }


@pytest.mark.django_db
def test_session_mail_filter_notes_expose_remove_filter_metadata(orga_client, event, mail_audience):
    question = mail_audience['question']
    response = orga_client.get(
        event.orga_urls.compose_mails_sessions,
        {
            'state': SubmissionStates.SUBMITTED,
            'q': 'Lametta',
            'question': question.pk,
            'answer': 'M',
            'unanswered': '1',
        },
        secure=True,
    )
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, 'html.parser')

    notes_container = soup.select_one('[data-filter-notes]')
    assert notes_container is not None
    notes = notes_container.select('[data-filter-note]')
    assert len(notes) == 2

    question_link = notes[0].select_one('[data-remove-filter]')
    assert question_link is not None
    assert question_link['data-remove-filter'] == 'question,answer,answer__options,unanswered'
    question_href_qs = parse_qs(urlparse(question_link['href']).query)
    assert question_href_qs.get('state') == [SubmissionStates.SUBMITTED]
    assert question_href_qs.get('q') == ['Lametta']
    for removed_key in ('question', 'answer', 'answer__options', 'unanswered'):
        assert removed_key not in question_href_qs

    search_link = notes[1].select_one('[data-remove-filter]')
    assert search_link is not None
    assert search_link['data-remove-filter'] == 'q'
    search_href_qs = parse_qs(urlparse(search_link['href']).query)
    assert search_href_qs.get('state') == [SubmissionStates.SUBMITTED]
    assert search_href_qs.get('question') == [str(question.pk)]
    assert 'q' not in search_href_qs


@pytest.mark.django_db
def test_session_mail_recipients_and_send_reflect_removed_filters(orga_client, event, mail_audience):
    question = mail_audience['question']
    recipients_url = event.orga_urls.compose_mails_sessions_recipients

    with_search = orga_client.get(
        recipients_url,
        {'state': SubmissionStates.SUBMITTED, 'q': 'Lametta'},
        secure=True,
    ).json()
    assert with_search['count'] == 1
    assert [r['email'] for r in with_search['recipients']] == ['alice@example.com']

    with_question = orga_client.get(
        recipients_url,
        {'state': SubmissionStates.SUBMITTED, 'question': question.pk, 'answer': 'M'},
        secure=True,
    ).json()
    assert with_question['count'] == 1
    assert [r['email'] for r in with_question['recipients']] == ['alice@example.com']

    without_removed_filter = orga_client.get(
        recipients_url,
        {'state': SubmissionStates.SUBMITTED},
        secure=True,
    ).json()
    assert without_removed_filter['count'] == 2
    assert [r['email'] for r in without_removed_filter['recipients']] == [
        'alice@example.com',
        'bob@example.com',
    ]

    response = orga_client.post(
        f'{event.orga_urls.compose_mails_sessions}?state={SubmissionStates.SUBMITTED}',
        data={
            'action': 'draft',
            'state': SubmissionStates.SUBMITTED,
            'bcc': '',
            'reply_to': '',
            'subject_0': 'Updated audience',
            'text_0': 'Body kept after filter removal',
        },
        secure=True,
    )
    assert response.status_code == 302
    with scope(event=event):
        addressed = {user.email for mail in QueuedMail.objects.filter(is_draft=True) for user in mail.to_users.all()}
    assert addressed == {'alice@example.com', 'bob@example.com'}


def test_mail_recipients_js_remove_filter_keeps_message_and_refreshes_count():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')

    js_source = MAIL_RECIPIENTS_JS.read_text(encoding='utf-8')
    runner = r"""
const jsSource = process.argv[1];

class FakeClassList {
    constructor() { this.classes = new Set(); }
    toggle(name, force) {
        if (force === undefined) {
            if (this.classes.has(name)) this.classes.delete(name);
            else this.classes.add(name);
            return this.classes.has(name);
        }
        if (force) this.classes.add(name);
        else this.classes.delete(name);
        return force;
    }
    contains(name) { return this.classes.has(name); }
}

class FakeElement {
    constructor({ id = "", tagName = "DIV", name = "", value = "", dataset = {}, attrs = {} } = {}) {
        this.id = id;
        this.tagName = tagName;
        this.name = name;
        this.value = value;
        this.dataset = { ...dataset };
        this.attrs = { ...attrs };
        this.children = [];
        this.parentNode = null;
        this.listeners = {};
        this.hidden = false;
        this.disabled = false;
        this.textContent = "";
        this.classList = new FakeClassList();
        this.focused = false;
    }
    appendChild(child) {
        child.parentNode = this;
        this.children.push(child);
        return child;
    }
    append(...nodes) { nodes.forEach((n) => this.appendChild(n)); }
    replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
    addEventListener(type, fn) {
        (this.listeners[type] ||= []).push(fn);
    }
    dispatchEvent(event) {
        event.target ||= this;
        let cur = this;
        while (cur) {
            event.currentTarget = cur;
            for (const fn of cur.listeners[event.type] || []) fn(event);
            cur = event.bubbles ? cur.parentNode : null;
        }
    }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    hasAttribute(k) { return k in this.attrs; }
    remove() {
        if (!this.parentNode) return;
        this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
        this.parentNode = null;
    }
    contains(node) {
        if (node === this) return true;
        return this.children.some((c) => c.contains(node));
    }
    focus() {
        this.focused = true;
        document.activeElement = this;
    }
    matches(sel) {
        return sel.split(",").map((s) => s.trim()).some((part) => {
            if (part.startsWith("#")) return this.id === part.slice(1);
            if (part === "[data-filter-notes]") return "filterNotes" in this.dataset;
            if (part === "[data-filter-note]") return "filterNote" in this.dataset;
            if (part === "[data-remove-filter]") return "removeFilter" in this.dataset;
            if (part === ".composer-filters") return this.attrs.class === "composer-filters";
            if (part === 'button[name="action"][value="send"]') {
                return this.name === "action" && this.value === "send";
            }
            if (part === 'button[name="action"][value="draft"]') {
                return this.name === "action" && this.value === "draft";
            }
            if (part === "form") return this.tagName === "FORM";
            if (part === "[data-filter-note] [data-remove-filter]") {
                return "removeFilter" in this.dataset && Boolean(this.closest("[data-filter-note]"));
            }
            return false;
        });
    }
    closest(sel) {
        let cur = this;
        while (cur) {
            if (cur.matches(sel)) return cur;
            cur = cur.parentNode;
        }
        return null;
    }
    querySelectorAll(sel) {
        const out = [];
        const walk = (node) => {
            for (const child of node.children) {
                if (child.matches(sel)) out.push(child);
                walk(child);
            }
        };
        walk(this);
        return out;
    }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}

const form = new FakeElement({ tagName: "FORM" });
const notesContainer = new FakeElement({ dataset: { filterNotes: "" } });
const questionNote = new FakeElement({ tagName: "P", dataset: { filterNote: "" } });
const questionLink = new FakeElement({
    tagName: "A",
    dataset: { removeFilter: "question,answer,answer__options,unanswered" },
});
questionNote.appendChild(questionLink);

const searchNote = new FakeElement({ tagName: "P", dataset: { filterNote: "" } });
const searchLink = new FakeElement({
    tagName: "A",
    dataset: { removeFilter: "q" },
});
searchNote.appendChild(searchLink);
notesContainer.append(questionNote, searchNote);

const filtersDiv = new FakeElement({ attrs: { class: "composer-filters" } });
const stateInput = new FakeElement({ tagName: "INPUT", name: "state", value: "submitted" });
filtersDiv.appendChild(stateInput);

const subjectInput = new FakeElement({
    tagName: "INPUT",
    id: "id_subject_0",
    name: "subject_0",
    value: "Typed subject",
});
const textInput = new FakeElement({
    tagName: "TEXTAREA",
    id: "id_text_0",
    name: "text_0",
    value: "<p>Typed body</p>",
});

const badge = new FakeElement({
    id: "recipient-count",
    dataset: { labelOne: "recipient", labelOther: "recipients", labelNone: "No recipients selected" },
});
const summary = new FakeElement({
    id: "recipient-summary",
    dataset: {
        requiresAudience: "",
        labelOne: "recipient selected",
        labelOther: "recipients selected",
        labelNone: "Select at least one recipient or audience filter before sending this email.",
        labelUnavailable: "The recipient count is unavailable.",
    },
});
const trigger = new FakeElement({
    id: "show-recipient-list",
    tagName: "BUTTON",
    dataset: { recipientsUrl: "/orga/event/e/mails/compose/sessions/recipients" },
});
const listBody = new FakeElement({ id: "recipient-list-body" });
const sendButton = new FakeElement({ tagName: "BUTTON", name: "action", value: "send" });
const draftButton = new FakeElement({ tagName: "BUTTON", name: "action", value: "draft" });

form.append(
    notesContainer,
    filtersDiv,
    subjectInput,
    textInput,
    badge,
    summary,
    trigger,
    listBody,
    sendButton,
    draftButton,
);

const root = new FakeElement({ tagName: "BODY" });
root.appendChild(form);

const document = {
    readyState: "complete",
    activeElement: null,
    addEventListener() {},
    querySelector: (sel) => root.querySelector(sel),
    querySelectorAll: (sel) => root.querySelectorAll(sel),
};

const currentUrl = new URL(
    "https://testserver/orga/event/e/mails/compose/sessions/?state=submitted&question=7&answer=M&answer__options=3&unanswered=1&q=Lametta"
);
const window = {
    location: {
        get href() { return currentUrl.href; },
        get search() { return currentUrl.search; },
    },
    history: {
        state: { marker: 1 },
        replaceState(_state, _title, nextUrl) {
            const parsed = new URL(nextUrl, currentUrl.origin);
            currentUrl.href = parsed.href;
        },
    },
    setTimeout,
    clearTimeout,
};

class FakeFormData {
    constructor(f) { this.form = f; }
    forEach(cb) {
        for (const el of [stateInput, subjectInput, textInput]) {
            cb(el.value, el.name);
        }
    }
}

const fetchCalls = [];
const fetch = async (rawUrl) => {
    fetchCalls.push(rawUrl);
    const parsed = new URL(rawUrl, currentUrl.origin);
    const params = parsed.searchParams;
    let count = 0;
    if (params.get("q") && params.get("question")) count = 1;
    else if (params.get("q")) count = 1;
    else if (params.get("state")) count = 2;
    return {
        ok: true,
        async json() { return { count, recipients: [] }; },
    };
};

globalThis.document = document;
globalThis.window = window;
globalThis.FormData = FakeFormData;
globalThis.fetch = fetch;

const fn = new Function(jsSource);
fn();

const flush = () => new Promise((resolve) => setTimeout(resolve, 20));

(async () => {
    await flush();
    if (badge.textContent !== "1 recipient") {
        throw new Error(`Expected initial count "1 recipient", got "${badge.textContent}"`);
    }

    // Modified click (Ctrl+click) should not intercept navigation or alter state.
    let preventedOnModified = false;
    questionLink.dispatchEvent({
        type: "click",
        button: 0,
        ctrlKey: true,
        preventDefault() { preventedOnModified = true; },
    });
    if (preventedOnModified || !notesContainer.contains(questionNote)) {
        throw new Error("Modified click should not prevent default or remove note");
    }

    // Primary click with focus on custom-field link removes only custom-field params and moves focus to search link.
    questionLink.focus();
    let preventedQuestion = false;
    questionLink.dispatchEvent({
        type: "click",
        button: 0,
        preventDefault() { preventedQuestion = true; },
    });
    await flush();
    if (!preventedQuestion) throw new Error("Expected preventDefault on question remove link");
    if (subjectInput.value !== "Typed subject" || textInput.value !== "<p>Typed body</p>") {
        throw new Error("Subject or message was lost after removing custom field filter");
    }
    for (const k of ["question", "answer", "answer__options", "unanswered"]) {
        if (currentUrl.searchParams.has(k)) throw new Error(`Expected ${k} to be removed from URL`);
    }
    if (currentUrl.searchParams.get("q") !== "Lametta" || currentUrl.searchParams.get("state") !== "submitted") {
        throw new Error(`Unexpected URL after custom field removal: ${currentUrl.href}`);
    }
    if (notesContainer.contains(questionNote) || !notesContainer.contains(searchNote)) {
        throw new Error("Expected only custom field note to be removed");
    }
    if (document.activeElement !== searchLink) {
        throw new Error("Expected keyboard focus to move to remaining remove-filter link");
    }

    // Primary click on search link removes search param, clears container, and refreshes count to 2.
    let preventedSearch = false;
    searchLink.dispatchEvent({
        type: "click",
        button: 0,
        preventDefault() { preventedSearch = true; },
    });
    await flush();
    if (!preventedSearch) throw new Error("Expected preventDefault on search remove link");
    if (subjectInput.value !== "Typed subject" || textInput.value !== "<p>Typed body</p>") {
        throw new Error("Subject or message was lost after removing search filter");
    }
    if (currentUrl.searchParams.has("q") || currentUrl.searchParams.get("state") !== "submitted") {
        throw new Error(`Unexpected URL after search removal: ${currentUrl.href}`);
    }
    if (form.querySelector("[data-filter-notes]") !== null) {
        throw new Error("Expected empty filter notes container to be removed");
    }
    if (badge.textContent !== "2 recipients" || summary.textContent !== "2 recipients selected") {
        throw new Error(
            `Expected count 2 after search removal, got badge="${badge.textContent}", summary="${summary.textContent}"`
        );
    }
    if (sendButton.disabled || draftButton.disabled) {
        throw new Error("Expected send and draft buttons to stay enabled for 2 recipients");
    }

    // Dropping the remaining state filter disables sending when no filters remain.
    stateInput.value = "";
    stateInput.dispatchEvent({ type: "change", bubbles: true });
    await new Promise((resolve) => setTimeout(resolve, 350));
    if (badge.textContent !== "No recipients selected" || !sendButton.disabled || !draftButton.disabled) {
        throw new Error("Expected empty audience to disable send and draft buttons");
    }

    console.log(JSON.stringify({ ok: true, fetchCalls }));
})().catch((err) => {
    console.error(err);
    process.exit(1);
});
"""
    proc = subprocess.run(
        [node, '-e', runner, js_source],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert any(call.endswith('?state=submitted') for call in result['fetchCalls'])

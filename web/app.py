"""The screens. Each role only sees the pages it can use; the services check
the role again, so hiding a page here is not what protects it."""

from datetime import datetime

import api
import streamlit as st

STATUS = {"processing": "⏳ Processing", "ready": "✅ Ready", "failed": "❌ Failed"}


def session() -> api.Session:
    return st.session_state["session"]


def end_session() -> None:
    st.session_state.clear()
    st.rerun()


# --- Login ---


def login_page() -> None:
    st.title("AI Course Assistant")
    login_tab, register_tab = st.tabs(["Log in", "Create a student account"])
    with login_tab, st.form("login"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Log in"):
            log_in(email, password)
    with register_tab, st.form("register"):
        full_name = st.text_input("Full name")
        email = st.text_input("Email")
        password = st.text_input("Password, at least 8 characters", type="password")
        if st.form_submit_button("Create account"):
            try:
                api.register(email, password, full_name)
            except api.ApiError as error:
                st.error(str(error))
            else:
                log_in(email, password)


def log_in(email: str, password: str) -> None:
    try:
        st.session_state["session"] = api.login(email, password)
    except api.ApiError as error:
        st.error(str(error))
    else:
        st.rerun()


# --- Ask ---


def save_rating(answer_id: str) -> None:
    choice = st.session_state[f"rating-{answer_id}"]
    if choice is None:  # clicked the same thumb again; the saved rating stays
        return
    try:
        session().rate(answer_id, helpful=choice == 1)
    except (api.ApiError, api.LoginRequired) as error:
        st.toast(f"Your rating was not saved. {error}")
    else:
        st.toast("Thanks for your rating.")


def show_answer(answer: dict) -> None:
    st.markdown(answer["answer"])
    for number, source in enumerate(answer["sources"], start=1):
        with st.expander(f"[{number}] {source['file_name']}, page {source['page']}"):
            st.text(source["excerpt"])
    details = [f"Model: {answer['model']}", f"Search: {answer['retriever']}"]
    if answer["tools_used"]:
        details.append(f"Tools: {', '.join(answer['tools_used'])}")
    st.caption(" · ".join(details))
    st.feedback(
        "thumbs", key=f"rating-{answer['id']}", on_change=save_rating, args=(answer["id"],)
    )


def ask_page() -> None:
    st.title("Ask about your course")
    history = st.session_state.setdefault("history", [])
    if not history:
        st.write(
            "Answers come only from your course documents, with the page number, "
            "and from course tools such as the calendar."
        )
    for question, answer in history:
        st.chat_message("user").write(question)
        with st.chat_message("assistant"):
            show_answer(answer)

    question = st.chat_input("Type your question", max_chars=1000)
    if question:
        st.chat_message("user").write(question)
        try:
            with st.spinner("Searching the course materials..."):
                answer = session().ask(question)
        except api.ApiError as error:
            st.error(str(error))
            return
        history.append((question, answer))
        st.rerun()


# --- Documents ---


@st.fragment(run_every=3)
def document_list() -> None:
    """Refreshes itself, so the status changes without reloading the page."""
    try:
        documents = session().list_documents()
    except api.LoginRequired:
        end_session()
    except api.ApiError as error:
        st.error(str(error))
        return
    if not documents:
        st.write("No documents yet.")
    for document in documents:
        with st.container(border=True):
            details, action = st.columns([5, 1], vertical_alignment="center")
            details.text(document["file_name"])
            pages = f" · {document['pages']} pages" if document["pages"] else ""
            details.text(f"{STATUS[document['status']]} · {document['topic']}{pages}")
            if document["error"]:
                details.error(document["error"])
            if session().is_instructor and action.button("Delete", key=document["id"]):
                try:
                    session().delete_document(document["id"])
                except api.LoginRequired:
                    end_session()
                except api.ApiError as error:
                    st.error(str(error))
                else:
                    st.rerun(scope="fragment")


def upload_form() -> None:
    with st.form("upload", clear_on_submit=True):
        file = st.file_uploader("PDF with selectable text, up to 20 MB", type="pdf")
        topic = st.text_input("Topic", placeholder="e.g. Component interfaces")
        submitted = st.form_submit_button("Upload")
    if not submitted:
        return
    if file is None or not topic.strip():
        st.warning("Choose a PDF and enter its topic.")
        return
    try:
        session().upload_document(file.name, file.getvalue(), topic)
    except api.ApiError as error:
        st.error(str(error))
    else:
        st.success(f"{file.name} was uploaded and is being processed.")


def documents_page() -> None:
    st.title("Course documents")
    if session().is_instructor:
        upload_form()
    document_list()


# --- Alerts ---


def alerts_page() -> None:
    st.title("Alerts")
    try:
        alerts = session().list_alerts()
        if not alerts:
            st.write("No alerts yet. You will see one when new course material is ready.")
        for alert in alerts:
            with st.container(border=True):
                details, action = st.columns([4, 1], vertical_alignment="center")
                details.text(("" if alert["read"] else "🔵 ") + alert["title"])
                details.text(alert["message"])
                created = datetime.fromisoformat(alert["created_at"]).astimezone()
                details.caption(f"{created:%d %B %Y, %H:%M}")
                if not alert["read"] and action.button("Mark as read", key=alert["id"]):
                    session().mark_as_read(alert["id"])
                    st.rerun()
    except api.ApiError as error:
        st.error(str(error))


# --- Report ---


def report_page() -> None:
    st.title("Usage report")
    try:
        topics = [item["name"] for item in session().usage_report({})["by_topic"]]
        first, last, topic_column = st.columns(3)
        chosen = {
            "from": first.date_input("From", value=None),
            "to": last.date_input("To", value=None),
            "topic": topic_column.selectbox("Topic", topics, index=None, placeholder="All"),
        }
        filters = {name: str(value) for name, value in chosen.items() if value}
        report = session().usage_report(filters)
        show_report(report)
        if report["total_questions"]:
            pdf, excel, _ = st.columns([1, 1, 2])
            pdf.download_button(
                "Download PDF", session().export_report(filters, "pdf"), "usage-report.pdf"
            )
            excel.download_button(
                "Download Excel", session().export_report(filters, "xlsx"), "usage-report.xlsx"
            )
    except api.ApiError as error:
        st.error(str(error))


def show_report(report: dict) -> None:
    measures = {
        "Questions": "total_questions",
        "Not found": "not_found",
        "Helpful": "helpful",
        "Not helpful": "not_helpful",
    }
    for column, (label, name) in zip(st.columns(4), measures.items()):
        column.metric(label, report[name])
    if not report["total_questions"]:
        st.write("No questions match these filters.")
        return
    st.subheader("Questions by day")
    show_bars(report["by_day"], "Day")
    st.subheader("Questions by topic")
    show_bars(report["by_topic"], "Topic", horizontal=True)
    st.subheader("Tool usage")
    if report["by_tool"]:
        show_bars(report["by_tool"], "Tool", horizontal=True)
    else:
        st.write("No tools were used.")


def show_bars(counts: list[dict], label: str, horizontal: bool = False) -> None:
    data = {label: [item["name"] for item in counts], "Questions": [i["count"] for i in counts]}
    st.bar_chart(data, x=label, y="Questions", horizontal=horizontal, height=220)


# --- Navigation ---


def main() -> None:
    st.set_page_config(page_title="AI Course Assistant", page_icon="📚")
    if "session" not in st.session_state:
        st.navigation([st.Page(login_page, title="Log in")], position="hidden").run()
        return
    try:
        unread = len(session().list_alerts(unread_only=True))
    except api.ApiError:
        unread = 0  # the other pages must work without alerts
    pages = [
        st.Page(ask_page, title="Ask", icon="💬", default=True),
        st.Page(documents_page, title="Documents", icon="📄"),
        st.Page(alerts_page, title=f"Alerts ({unread})" if unread else "Alerts", icon="🔔"),
    ]
    if session().is_instructor:
        pages.append(st.Page(report_page, title="Usage report", icon="📊"))
    page = st.navigation(pages)
    with st.sidebar:
        st.text(session().user["full_name"])
        st.caption(session().user["role"].capitalize())
        if st.button("Log out"):
            try:
                session().logout()
            except api.ApiError:
                pass  # this browser forgets the session anyway
            end_session()
    page.run()


if __name__ == "__main__":
    try:
        main()
    except api.LoginRequired:
        end_session()

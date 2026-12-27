"""Step 3 of part 2: the chat page, opened in the browser on this computer.

Run from the project folder:
    .venv\\Scripts\\python -m streamlit run part2/chat.py

Streamlit runs this whole file again after every message.
Only st.session_state survives between runs, so the conversation is kept there.
The procedures are the same for every conversation,
so they are read once and kept in Streamlit's cache.
"""

import streamlit as st

from ask_model import ToolError, ask, format_answer, load_procedures

st.set_page_config(page_title="שאלות על הנהלים")

# Hebrew is written from right to left, and Streamlit has no default setting for it.
st.markdown(
    "<style>.stApp, .stApp h1, .stApp p, .stApp li, .stApp textarea "
    "{direction: rtl; text-align: right;}</style>",
    unsafe_allow_html=True, ##Allows the inclusion of formatting code.
     ## It's safe here, because the text is fixed and we wrote it ourselves.
)

st.title("שאלות על נוהלי החברה")

# The cache makes this run once, when the page first opens, and not again after every
# message. To use procedures that were changed, stop the tool and run it again.
read_once = st.cache_data(load_procedures, show_spinner=False)
try:
    procedures = read_once()
except ToolError as error:
    # Without procedures there is nothing to answer from, so the chat is not shown.
    st.error(str(error))
    st.stop()

# Each turn is one question and its answer, as text: {"question": ..., "answer": ...}
# The turns disappear when the page is closed or refreshed.
if "turns" not in st.session_state or st.button("שיחה חדשה"):
    st.session_state.turns = [] ## Starts with an empty list upon first entry, or by clicking "New Conversation."

for turn in st.session_state.turns: ## Redrawing all the previous questions and answers
    st.chat_message("user").write(turn["question"])
    st.chat_message("assistant").write(turn["answer"])

question = st.chat_input("כתבו שאלה")
if question:
    st.chat_message("user").write(question)
    try:
        with st.spinner("מחפש בנהלים..."):
            answer = format_answer(ask(question, st.session_state.turns, procedures))
        st.chat_message("assistant").write(answer)
        st.session_state.turns.append({"question": question, "answer": answer})
    except ToolError as error:
        # A red box, so a technical problem never looks like the answer "not found".
        # It is not saved as a turn, because it is not part of the conversation.
        st.error(str(error))

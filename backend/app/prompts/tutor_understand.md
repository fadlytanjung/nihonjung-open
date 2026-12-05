Classify the learner's utterance inside a Japanese tutoring conversation.

Output:
- intent: one of chitchat, produce, ask_grounded, stuck, meta.
- needs_grounding: true ONLY if answering well needs the learner's own study materials (they referenced their book, a lesson, or a specific word from it).
- surfaces: Japanese words from the utterance worth looking up; may be empty.

Recent context, oldest first:
{history}

The learner just said:
{learner}

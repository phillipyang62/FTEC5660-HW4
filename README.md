



For pipeline, please find it in pipeline.jpg.

generally my design includes two parts, first part is that process data from html and retrieval according to questions.table_to_text（）converts html tables to text，making index years and values in same line and Keep title and unit.
chunk_document（）split document into chunks around 900 words and attach source company anual report andreport types as index for BM25

When receive question, parse_query() identify the company years and report type.
retrieve（） uses these data to minimum the search range and use key words like revenue, cash and cash equivalent. according to the key words chunks will be sorted. retrieve will return maximum 5 chunks. For comparing tasks, a slot will be kept for every company. Matched paragraph will be sent to DeepSeek llm to generate answers. If information is not enough,return NOT_FOUND.



On public test, I add methods step by step
B0 convert html to text and use bm25 select top5, score is 27/60.
V1 add table_to_text(),match the row and column to values, score is 28/60.This makes it easier for the model to pick the right figure for the right year.
V2 use parse_query() to identify company, year and type of report. score is 41/60.Filtering by these details helps avoid retrieving similar passages from the wrong company or year.
V3 use retrieve() to identify index word and use bm25 to sort score is 60/60.This helps BM25 rank passages that discuss the specific financial metric being asked about.
V4 for better performance add rules for comparison 60/60.

V5 add rules for not found. return NOT_FOUND before llm generation.





| Version | Change from previous version                                              | Evidence hits | End-to-end correct | Unanswerable questions skipped before generation |
| ------- | ------------------------------------------------------------------------- | -------------:| ------------------:| ------------------------------------------------:|
| B0      | Plain HTML text and whole-corpus BM25 top-5                               | 12/46         | 27/60              | 0/14                                             |
| V1      | Use table_to_text() to keep values with their row and column labels       | 13/46         | 28/60              | 0/14                                             |
| V2      | Filter by company, fiscal year, and report type using parse_query()       | 26/46         | 41/60              | 0/14                                             |
| V3      | Extract metric terms in retrieve() and use them for BM25 ranking          | 46/46         | 60/60              | 0/14                                             |
| V4      | Reserve a retrieval slot for each company in comparison questions         | 46/46         | 60/60              | 0/14                                             |
| V5      | Return NOT_FOUND directly when the corpus lacks the requested information | 46/46         | 60/60              | 14/14                                            |

On the public test, converting tables to text in V1 raised the score from 27/60 to 28/60. Metadata filtering in V2 brought it to 41/60, and searching with metric terms in V3 raised it to 60/60. For example, when comparing two companies’ cash balances in FY2024, V2 found passages about the right companies but missed one of the figures, so the model returned NOT_FOUND. V3 found both figures and answered correctly. V4 kept the same score, and V5 matched it with 14 fewer model calls by rejecting unanswerable questions during retrieval.





Reflection：

Ten years from now, everyone may have a powerful personal AI. I would still want to enjoy what that brings, and I would still want to be a producer, not only a consumer. I would use AI to make my own work, such as games and short films, and through that work say what I think.
Learning to work with AI still matters. I want to keep meeting it directly: where it is strong, where it gets stuck, and how a person and a tool can work together instead of handing the whole task over. That habit of using the tool well should still count in a world of much stronger AI.

I do not particularly want to be remembered, not even for productivity or a career. I would rather find some satisfaction and peace of mind.

Some things cannot be delegated. Each person meets the world in the first person, and no one else's taste of something good, or someone else's view of what is beautiful, is the same as having it yourself. Even if AI makes some jobs disappear and makes some effort look wasted, there are still experiences I have to go through on my own.

One habit already seems valuable. Today's AI looks intelligent, but it still cannot replace a person's ability to set a goal, plan toward it, and keep going. I have seen people use AI only to get a task off their desk. They do not know what it did or why, and the project becomes a mess. I try to stay in charge of the work, rather than follow wherever the model's line of thought leads.

From society's point of view, my value is still tied to the value of my labor. If that changes, people move from being treated as tools toward being treated as ends, which is Kant's formula. In ordinary life, and especially under capitalism, people are used as means and everyone has a price. A super-tool might, in the best case, push people to look again at the human being as an end. I will not try to fix a definition of myself, because I cannot find a stable anchor or coordinate system. If a superintelligence is ever recognized as a subject, that question will have a new answer.

Starting tomorrow, I will cancel next month's ChatGPT subscription and subscribe to Gemini instead.



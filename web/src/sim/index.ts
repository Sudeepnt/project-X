/**
 * The simulation on screen: its opinions and "ask anything".
 *
 * For the cockpit, two ready pieces that need only the business:
 *   <SimOpinions bid={bid} />   the current opinions (nothing at all when there are none)
 *   <SimAsk bid={bid} />        the ask box with the answer to what was just asked
 * And for a box that sends many kinds of sentence and wants one promise:
 *   const q = await askAndWait(bid, text)   // a Question: status, answer.headline, reply, missing
 * The What if page and the employee desk are built from the same parts with a `Place`.
 */
export { AnswerBody, AnswerCard, askedBy } from "./Answer";
export { AskPanel, SimAsk } from "./Ask";
export {
  type Asking,
  askAndWait,
  clientPlace,
  deskPlace,
  type Place,
  stillWorking,
  useAsk,
  useEarlierOpinions,
  useIdeas,
  useLookAgain,
  useOpinions,
  useQuestion,
  useQuestions,
} from "./data";
export { QuestionHistory } from "./History";
export { Knows } from "./Knows";
export { OpinionItem, OpinionsCard, SimOpinions } from "./Opinions";
export type { Answer, Idea, Opinion, OpinionAction, Opinions, Question } from "./types";
export { WorldAtDesk, WorldOutside } from "./World";

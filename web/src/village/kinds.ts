/** The kinds of work that need a person, in words. Shared by the founder's list and the employee's queue. */
export const KIND: Record<string, string> = {
  approve: "Approve or reject",
  choose: "Make a choice",
  do: "Do by hand",
  second_approval: "Second approval",
  finalise: "Finish an agent's work",
  take_over: "Take over what failed",
  ask: "Asked for a person",
  answer: "Answer a customer",
};

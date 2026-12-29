# Related work for the call audit (cho, 2026-12-29)

**Question.** Has somebody already measured, call by call, whether the new pictures change what an LLM robot agent does next?

**Answer.** I found no paper that does this for a robot agent that outputs poses. But each ingredient exists somewhere, so the idea must not be presented as new in itself. What can be claimed is the measurement in this setting and what it shows.

**How far to trust this.** 16 web searches on 2026-12-29, on top of the list in cho's method note of 2026-12-18. Of 16 papers I extracted the full text, but read only the passages found by searching for the relevant terms. Entries marked † I know from the abstract, a machine summary of the page or a search result only. A paper can have been missed, above all from the last weeks. Every number has to be checked against the paper before it is cited.

## 1. The closest work

| Work | What it does | How the audit differs |
|---|---|---|
| **Agent-Omit** ([2602.04284](https://arxiv.org/abs/2602.04284), ICML 2026) | Leaves out the observation (or the thought) of one turn, lets the agent go on, and compares final accuracy and tokens. Finds that observations of middle turns can often be left out. Qwen3-8B on WebShop | **The nearest in method.** It looks at the final outcome, not at the decision itself; text only; it gives no reasons for a difference |
| **Causal Agent Replay** ([2606.08275](https://arxiv.org/abs/2606.08275)) | Replays a recorded run with one step changed, an observation too. Drawing the same step again from the same model is its "null" case | **Has our control.** Repeating a request to see how much the model varies anyway is not our invention. Its aim is to find the step that caused a failure, for text agents |
| **SpecRUA** ([2612.14929](https://arxiv.org/abs/2612.14929)) | A drafter prepares the next grasp of a robot agent without images. 69 % of the drafts match what the main model then does | One kind of call only, and used for speed. I found no figure for how often the main model would match itself, so the 69 % cannot be read as the share of unneeded looks |
| **Speculative Actions** ([2510.04371](https://arxiv.org/abs/2510.04371)) | Guesses the next action before the result of the last one is in. Up to 55 % right. Games, shopping, web search | The same question used for speed; no robot, no reasons |
| **AgenticCache** ([2604.24039](https://arxiv.org/abs/2604.24039)) | Shows that the next high-level plan can often be predicted from the current one, and reuses plans | Counts which plan follows which. It does not ask the model again without the observation. No poses |
| **EOCV** ([2611.02438](https://arxiv.org/abs/2611.02438)) † | Writes down what it expects after each action and replans only if the observation differs. 67 % (text) and 29 % (images) of the checked actions matched | The same structure as cho's picture check, one more reason not to claim that check. Compares observations, not decisions |
| **Active perception in robot policies** ([2612.20083](https://arxiv.org/abs/2612.20083)) | The model may ask for further views. 88 % of them add visual information, and success rises | Says that views *carry* information. The audit asks whether information *changes the decision* |

## 2. Work that limits what we can say

- **Looking more often can help.** JustRUA ([2611.16009](https://arxiv.org/abs/2611.16009)) stops every motion after 20 control steps so that the model looks earlier. Its score on precision tasks rises from 9.4 to 25.0. PyRUA-Lean ([2610.01939](https://arxiv.org/abs/2610.01939)) shows images only on demand instead of after every move, and success falls from 83.0 to 68.5 %. So "many looks do not change the decision" must not become "looks can be left out". Our own data cannot show that either.
- **In another setting nearly every call changes the plan.** BRACE ([2608.01428](https://arxiv.org/abs/2608.01428)) counts 91 to 99 % plan changes per replanning call, in a test setting built to study unstable replanning. Without a control for the model's own randomness, such a number mixes new information with chance. That is an argument for our control.
- **Several moves per call.** SOLVE ([2611.34750](https://arxiv.org/abs/2611.34750)) allows 1, 3 or 5 poses per call: 57, 36 and 34 calls per episode, with equal success. JustRUA's score rises from 38.0 to 42.0 with up to four moves per call, but only to 39.4 if the six episodes that used to run out of calls keep their old scores. Both passages report calls, not tokens. Our finding that Opus 5.6 needs half the calls but nearly the same tokens adds to this.
- **A cheap check between moves exists.** FlashRUA ([2612.13580](https://arxiv.org/abs/2612.13580)) reports 769 visual checks, of which 19 % stopped the motion. In our runs 9 % of the checks stopped it and 4.6 % changed the next decision. Not everything that stops a robot changes its plan, and that difference is worth reporting.

## 3. Further neighbours

- **Paying for observations** is an old topic in reinforcement learning, for example [Nam et al., NeurIPS 2021](https://neurips.cc/virtual/2021/poster/26563) † and [Bellinger et al.](https://arxiv.org/abs/2307.02620) †. The paper should place the audit there: it measures the value of an observation for a given model instead of learning when to observe.
- **When to plan again** for learned policies (VLA): for example [VLA-Corrector](https://arxiv.org/abs/2607.01804) †.
- **Do models use the picture at all?** [Evidence audit for embodied question answering](https://arxiv.org/abs/2611.01958) † compares final answers with and without images and does not look at single actions. [Looking Without Seeing](https://arxiv.org/abs/2612.18988) † does so inside vision-language models.
- **Unneeded tool calls** of digital agents, judged by a model: [CARE-PO](https://arxiv.org/abs/2611.12125) †.
- **"Counterfactual audit" as a term** is taken for visual agents that read documents under a budget of looks: [2611.24867](https://arxiv.org/abs/2611.24867) †. Our title should name the robot and the decision.

## 4. What we can claim

| Claim | Can it be made? |
|---|---|
| "We are the first to replay an agent without an observation" | **No** (Agent-Omit, Causal Agent Replay) |
| "We are the first to compare with the model's own variation" | **No** as a principle (Causal Agent Replay) |
| "We measure for a robot agent that outputs poses, look by look, whether the pictures change the next decision, against the model's own variation, and why" | **Yes, as far as I found** |
| "Of the looks where decisions differ, most differ in order or grouping, not because of something seen" | **Yes, as far as I found**, once a person has checked the labels |
| "A picture check between moves is new" | **No** (EOCV, FlashRUA) |
| "Several moves per call, planning ahead" | **No** (SOLVE, SpecRUA) |

## 5. What follows for the joint paper

1. **Cite Agent-Omit and Causal Agent Replay prominently** and say what is taken from them: leaving out an observation, and repeating as a control.
2. **Name the unit clearly:** the decision after one look, not the success of the episode. That is the real difference from both.
3. **The link to rah's method becomes more important.** An audit that predicts how often planning ahead pays (stage 3 of the joint design) was not found anywhere. It is also what a reviewer would ask for after "56 % confirm".
4. **Search again before submission,** and read Agent-Omit, Causal Agent Replay and SpecRUA in full.

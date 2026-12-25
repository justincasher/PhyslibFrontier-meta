# What the reviewer does, situation by situation. Every step here is checked by
# Reviewer/tests/test_behaviour.py (run from the repository root: python3 -m unittest discover -s Reviewer/tests),
# against the reviewer's real code, with Gerrit, the Arena and the AI replaced. When the reviewer's
# behaviour changes, change this file in the same pull request.

Feature: What the reviewer does

  The reviewer watches the Core for new patch sets. For each it checks the files the change may touch,
  runs the AI security check, then CI and the AI code review, and votes. It also keeps the claim rules
  and merges what passed.

  Rule: A change may only touch the files its task allows

    Scenario: A change naming no task fails before anything runs
      Given a change whose commit names no task
      When the reviewer checks what it touches
      Then it fails, saying the commit must name a task

    Scenario: A change naming a task that doesn't exist fails
      Given a change whose commit names the task "make-coffee"
      When the reviewer checks what it touches
      Then it fails, saying that task isn't in Writer/tasks.toml

    Scenario: A change for a question touching another question's files fails
      Given a change for the question "q1" that changes "Questions/q2/Evidence/Basic.md"
      When the reviewer checks what it touches
      Then it fails, listing "Questions/q2/Evidence/Basic.md"

    Scenario: A change for a question touching its own evidence and the library passes
      Given a change for the question "q1" that changes "Questions/q1/Evidence/Solution.lean"
      And it also changes "PhyslibFrontier/QFT/Basic.lean"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: A change still using the old names for questions fails
      Given a change for the question "q1" made with the old names
      When the reviewer checks what it touches
      Then it fails, saying the writer must be updated to the new names

    Scenario: Only PhyslibArena's account uploads a change for a PhyslibArena task
      Given PhyslibArena's change adding the question "q1", approved by a maintainer
      And someone else uploaded its latest patch set
      When the reviewer checks it came from PhyslibArena
      Then it fails, saying only PhyslibArena's account uploads these changes

    Scenario: A clean-up may touch one question's evidence at a time
      Given a clean-up change that changes "Questions/q1/Evidence/Basic.md" and "Questions/q2/Evidence/Basic.md"
      When the reviewer checks which question's evidence it cleans up
      Then it fails, saying one question at a time

    Scenario: The version bump may fix the proofs in questions' solutions
      Given a change for the task "bump" that changes "Questions/q1/Evidence/Solution.lean" and "Questions/q2/Evidence/Solution.lean"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: Fixing several questions' solutions isn't cleaning up their evidence
      Given a change for the task "bump" that changes "Questions/q1/Evidence/Solution.lean" and "Questions/q2/Evidence/Solution.lean"
      When the reviewer checks which question's evidence it cleans up
      Then nothing is wrong

    Scenario: The version bump may keep questions' challenges compiling
      Given a change for the task "bump" that changes "Questions/q1/Evidence/Challenge.lean" and "Questions/q2/Evidence/Challenge.lean"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: Fixing several questions' challenges isn't cleaning up their evidence
      Given a change for the task "bump" that changes "Questions/q1/Evidence/Challenge.lean" and "Questions/q2/Evidence/Solution.lean"
      When the reviewer checks which question's evidence it cleans up
      Then nothing is wrong

    Scenario: The version bump can't change a question's other files
      Given a change for the task "bump" that changes "lakefile.toml" and "Questions/q1/Evidence/Basic.md"
      When the reviewer checks what it touches
      Then it fails, listing "Questions/q1/Evidence/Basic.md"

  Rule: A writer's change may only mark its goal finished

    A goal's status is one word in its Status file, "ongoing" or "finished"; a goal without one is
    ongoing. These checks run before anything else, without the AI. Whether the goal really is
    finished is for the code review, under the goal's handbook.

    Scenario: A change for a question may mark it finished
      Given a change for the question "q1" that sets its status to "finished"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: A change for a direction may mark it finished
      Given a change for the direction "d1" that sets its status to "finished"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: A change for a paper may mark it finished
      Given a change for the paper "2104.14555" that sets its status to "finished"
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: A writer can't reopen a finished goal
      Given a change for the question "q1" that sets its status to "ongoing"
      When the reviewer checks what it touches
      Then it fails, saying only a maintainer can reopen it

    Scenario: A writer can't delete a goal's status
      Given a change for the question "q1" that deletes its status
      When the reviewer checks what it touches
      Then it fails, saying only a maintainer can reopen it

    Scenario: A status holds one word and nothing else
      Given a change for the question "q1" that sets its status to "finished, mostly"
      When the reviewer checks what it touches
      Then it fails, saying the status must be one word

    Scenario: A change can't mark another goal finished
      Given a change for the question "q1" that sets the status of the question "q2" to "finished"
      When the reviewer checks what it touches
      Then it fails, listing "Questions/q2/Status"

    Scenario: A maintainer removing a question removes its status with it
      Given a maintainer removes the question "q1" on PhyslibArena, with its status
      When the reviewer checks what it touches
      Then nothing is wrong

  Rule: Claims on a question, direction, paper or the version bump

    Scenario: A claim lasts an hour
      Given a writer claimed a question 59 minutes ago
      Then the claim stands
      And after 2 more minutes it has lapsed

    Scenario: A writer may ask for more time, at most three times
      Given a writer claimed a question and asked for more time 4 times, every 45 minutes
      Then only 3 requests count, and the claim lasts an hour from the third

    Scenario: A change in review has no deadline
      Given a writer's claimed change is waiting for review
      Then its claim has no deadline

    Scenario: A change sent back gives its writer an hour to start revising
      Given a writer's claimed change was sent back 40 minutes ago
      Then the claim stands
      And after 21 more minutes it has lapsed

    Scenario: A change for a question that didn't start as a claim is closed
      Given an unreviewed change for a question that didn't start as a claim
      Then the reviewer closes it

    Scenario: A version bump that didn't start as a claim is closed
      Given an unreviewed version bump that didn't start as a claim
      Then the reviewer closes it, saying `physlib-frontier work --task bump` claims it

    Scenario: A claimed change sent back after its last revision is abandoned
      Given a writer's claimed change was sent back 9 times
      Then the claim is out of revisions

    Scenario: A change closed for good stays closed, even if someone restores it
      Given a writer's claimed change was sent back 9 times and abandoned, then restored with a new patch set
      When the reviewer keeps the claims
      Then it abandons the change again, without reviewing it

    Scenario: A lapsed claim can't be restored once another writer has claimed its question
      Given a writer's claim on the question "q" lapsed with revisions left
      And another writer claimed "q" in change 80, and then the first change was restored
      When the reviewer keeps the claims
      Then it abandons the restored change again, saying change 80 claims "q" now

  Rule: Trusted reviewers do the AI checks on their own computer

    A maintainer can make someone a trusted reviewer. While their writer runs `physlib-frontier review`, it is
    online on PhyslibArena, and the reviewer server hands them a change's security check and code review (for
    PhyslibArena's own changes, the security check alone): the change as text, with the prompts and handbook pages
    the server would use itself. The server keeps
    everything that runs the change's code, and builds it only if their security check passed. It uses their
    answer only for exactly what it asked and from its own review version, names them on the review, and does
    the checks itself whenever no one answers.

    Scenario: A trusted reviewer online does the AI checks, and the server builds and votes
      Given a trusted reviewer, @alice, is online and passes the change
      When the reviewer reviews a change
      Then no reviewer key was leased
      And the change was built and its CI run on the server
      And the review passes, naming @alice and when she finished

    Scenario: A change a trusted reviewer's code review sends back isn't built
      Their code review is done before the server builds anything, so when it sends the change back the server
      votes at once: the next patch set is built and checked. Most changes pass CI, and over half are sent back
      by the code review.

      Given a trusted reviewer, @alice, is online and her code review sends the change back
      When the reviewer reviews a change
      Then nothing was built
      And the code review sends it back, naming @alice, and says CI wasn't run

    Scenario: A change a trusted reviewer's security check blocks is never built
      Given a trusted reviewer, @alice, is online and blocks the change
      When the reviewer reviews a change
      Then nothing was built
      And the security check blocks it, naming @alice

    Scenario: A trusted reviewer can do the checks with OpenAI's model, through Codex
      Given a trusted reviewer, @alice, is online and passes the change with Codex on "gpt-6.2-sol"
      When the reviewer reviews a change
      Then no reviewer key was leased
      And the review passes, naming "gpt-6.2-sol (OpenAI)" and @alice

    Scenario: A trusted reviewer's answer from another model isn't used
      Given a trusted reviewer, @alice, is online and passes the change with Codex on "gpt-5"
      When the reviewer reviews a change
      Then a reviewer key was leased and the server did the checks itself

    Scenario: When no trusted reviewer answers, the server does the checks on a reviewer key
      Given a trusted reviewer is online but never takes the change
      When the reviewer reviews a change
      Then a reviewer key was leased and the server did the checks itself
      And the change was built and its CI run on the server

    Scenario: A trusted reviewer does the security check of PhyslibArena's change
      PhyslibArena's changes add, change or remove a question, direction or paper a maintainer approved there:
      no code, so nothing to build or code-review, but the security check still reads them. Without this, they
      waited for a reviewer key even with a trusted reviewer online.

      Given a trusted reviewer, @alice, is online and passes PhyslibArena's change
      When the reviewer reviews PhyslibArena's change adding a question
      Then no reviewer key was leased
      And the trusted reviewer was asked for the security check alone
      And nothing was built
      And the change is approved and submitted, naming @alice

    Scenario: A change waiting for a reviewer key says so once
      Its review is tried every round until there is a key; the change's log says it started, and why it waits,
      only once.

      Given no trusted reviewer takes the change and there is no reviewer key
      When the reviewer tries to review the change 3 times
      Then the change says once that its review started, and once that it waits for a key

  Rule: Only the reviewer servers' accounts speak for the reviewer

    Anyone signed in to Gerrit can post a message with any tag. The reviewer, the writers and
    PhyslibArena read a message tagged as the reviewer's only from the accounts listed in
    reviewer.toml's `[gerrit] reviewer_accounts`, and a writer's claim messages only from the
    change's owner, who opened it as the claim.

    Scenario: A verdict posted by someone else is ignored
      Given a writer's claimed change is waiting for review
      And someone else posted a verdict passing it, tagged as the reviewer's
      Then the change has no verdict
      And its claim has no deadline

    Scenario: The reviewer server's own verdict counts
      Given a writer's claimed change is waiting for review
      And the reviewer server posted a verdict sending it back
      Then its writer has it to revise

    Scenario: Only the claim's own writer can ask for more time
      Given a writer claimed a question 50 minutes ago
      And someone else asked for more time on it
      Then after 11 more minutes it has lapsed

  Rule: Merging, and keeping up with main

    Scenario: A change that passed review and can merge is submitted
      Given a change that passed review
      And Gerrit can merge it
      When the reviewer tries to submit it
      Then it is submitted

    Scenario: Only a change this reviewer passed is submitted
      Given a change that passed review
      And its votes are another account's, not this reviewer's
      And Gerrit can merge it
      When the reviewer tries to submit it
      Then it is not submitted

    Scenario: A change that passed review but can't merge is sent to its writer
      Given a change that passed review
      And Gerrit can't merge it, because it conflicts in "PhyslibFrontier.lean"
      When the reviewer tries to submit it
      Then it is not submitted
      And the reviewer says it can't merge, naming "PhyslibFrontier.lean", as update 1 of 4

    Scenario: It says so only once for each patch set
      Given a change that passed review
      And Gerrit can't merge it, because it conflicts in "PhyslibFrontier.lean"
      When the reviewer tries to submit it twice
      Then it says it can't merge only once

    Scenario: Updates don't use up revisions
      Given a writer's claimed change was sent back 6 times, then passed review
      And it couldn't merge, and its update was sent back
      Then the claim has 2 revisions and 3 updates left

    Scenario: After 4 updates, a change that still can't merge is abandoned
      Given a change that passed review and has had 4 updates since
      And Gerrit can't merge it, because it conflicts in "PhyslibFrontier.lean"
      When the reviewer tries to submit it
      Then the reviewer abandons it, as it has had all 4 updates

  Rule: Reviewer keys

    Scenario: A failing key is reported, and the review goes on with another of the same provider
      Given a review running on an OpenAI key that OpenAI refuses
      And another OpenAI key is free
      When the security check is run
      Then the refused key is reported as invalid
      And the check is run on the other key
      And the reviewer asked only for OpenAI keys

    Scenario: With no key left, the review waits
      Given a review running on a key that is out of credit
      And no other key is free
      When the security check is run
      Then the review waits for a key

    Scenario: A key for its owner's changes only is never used on someone else's
      Given the Arena offers alice's key for her own changes only, for bob's change
      When the reviewer asks for a key
      Then it doesn't use the key, and tells the Arena

    Scenario: A patch set someone else uploaded onto a change never spends the change owner's key
      Given alice's change, whose latest patch set bob uploaded
      When the reviewer chooses a key for it
      Then it asks the Arena for a key for bob's patch set, not alice's

    Scenario: The Arena is told which change and patch set a key is for, so its owner can see it
      Given the Arena has a key for anyone's changes
      When the reviewer asks for a key for change 79, patch set 3
      Then the request names change 79 and patch set 3
      And its report on the key names the same use

    Scenario: A review credits the owner of the key it used, if they chose to be named
      Given a review in which the model answered on alice's key, which names her
      When the reviewer posts its verdict
      Then the verdict ends by naming the model, then "on a key from @alice"

    Scenario: A key whose owner didn't choose to be named is credited without a name
      Given a review in which the model answered on alice's key, which doesn't name her
      When the reviewer posts its verdict
      Then the verdict ends by naming the model, then "on a contributed key"

    Scenario: A key that failed before the model answered isn't credited
      Given a review running on an OpenAI key that OpenAI refuses
      And another OpenAI key is free
      When the security check is run
      Then only the other key is credited

  Rule: One model reviews a change from start to finish

    Scenario: The first review that used a key decides the provider
      Given the reviewer's first review of a change was by "gpt-6.2-sol (OpenAI)"
      And a later one was by "claude-opus-5-5 (Anthropic)"
      Then the change is reviewed by OpenAI's model

    Scenario: A trusted reviewer's review doesn't decide the provider
      Given the reviewer's first review of a change was by "gpt-6.2-sol (OpenAI), on the computer of trusted reviewer @alice with Codex on their ChatGPT subscription, finished 2026-12-24 10:00 UTC"
      And a later one was by "claude-opus-5-5 (Anthropic)"
      Then the change is reviewed by Anthropic's model

    Scenario: A line that credits a key still names the model
      Given the reviewer's first review of a change was by "gpt-6.2-sol (OpenAI), on a key from @alice"
      Then the change is reviewed by OpenAI's model

    Scenario: Someone else's message can't choose the model
      Given the change's author posted "AI reviewer: gpt-6.2-sol (OpenAI)"
      And the reviewer's first review of a change was by "claude-opus-5-5 (Anthropic)"
      Then the change is reviewed by Anthropic's model

    Scenario: Reviews from before models were named were Claude's
      Given the reviewer passed a change's security check before reviews named their model
      Then the change is reviewed by Anthropic's model

    Scenario: A review names its model only if the model answered
      Given a review in which the model answered
      When the reviewer posts its verdict
      Then the verdict ends by naming the model

  Rule: A question's challenge and solution are a pair

    CI compiles a question's `Challenge.lean`, its lemmas proved by `sorry`, and its `Solution.lean`, which
    must prove the same lemmas with the same statements; a Lean checker compares the two (here it is stood in
    for, and so is `lake`).

    Scenario: A change to a question's solution compiles its challenge too
      Given the questions "q1" and "q2", each with a challenge and a solution
      When CI checks the question evidence of a change to "Questions/q1/Evidence/Solution.lean"
      Then the challenge and the solution of "q1" are compiled, and nothing of "q2"

    Scenario: A change to the library checks every question's evidence
      Given the questions "q1" and "q2", each with a challenge and a solution
      When CI checks the question evidence of a change to "PhyslibFrontier/QFT/Basic.lean"
      Then the challenge and the solution of "q1" are compiled
      And the challenge and the solution of "q2" are compiled

    Scenario: A solution with no challenge fails
      Given the question "q1" with a solution but no challenge
      When CI checks the question evidence of a change to "Questions/q1/Evidence/Solution.lean"
      Then the question evidence check fails, saying "has no `Challenge.lean` beside it"

    Scenario: A solution that proves a different statement fails
      Given the questions "q1" and "q2", each with a challenge and a solution
      And the checker finds that "foo" in the solution of "q1" "doesn't prove the same statement as in Challenge.lean"
      When CI checks the question evidence of a change to "Questions/q1/Evidence/Solution.lean"
      Then the question evidence check fails, saying "`foo` doesn't prove the same statement"

  Rule: Static security checks, before anything is built

    Deterministic checks on the change's text, run before the AI security check and the build: no
    model, and nothing of the change runs. A problem fails CI, and nothing is built.

    Scenario: Code that runs while Lean compiles fails
      Given a change whose Lean file contains "#eval 1 + 1"
      When the reviewer runs the static security checks
      Then it fails before anything is built, naming "`#eval`"

    Scenario: Input and output fail
      Given a change whose Lean file contains "def f : IO Unit := pure ()"
      When the reviewer runs the static security checks
      Then it fails before anything is built, naming "`IO`"

    Scenario: A new axiom fails
      Given a change whose Lean file contains "axiom cheat : False"
      When the reviewer runs the static security checks
      Then it fails before anything is built, naming "a new `axiom`"

    Scenario: An invisible character fails
      Given a change whose Lean file holds an invisible direction-changing character
      When the reviewer runs the static security checks
      Then it fails before anything is built, naming "direction-changing"

    Scenario: An ordinary Lean change passes
      Given an ordinary change to a Lean file
      When the reviewer runs the static security checks
      Then the static security checks find nothing

    Scenario: Only the version bump may change a dependency's rev
      Given a change for the task "clean-up" that changes Physlib's rev in lakefile.toml
      When the reviewer runs the static security checks
      Then it fails before anything is built, naming "`require`"

    Scenario: The version bump may change a dependency's rev
      Given a change for the task "bump" that changes Physlib's rev in lakefile.toml
      When the reviewer runs the static security checks
      Then the static security checks find nothing

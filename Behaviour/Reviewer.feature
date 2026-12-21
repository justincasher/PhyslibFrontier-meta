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

    Scenario: The version bump can't change what a question asks
      Given a change for the task "bump" that changes "lakefile.toml" and "Questions/q1/Evidence/Challenge.lean"
      When the reviewer checks what it touches
      Then it fails, listing "Questions/q1/Evidence/Challenge.lean"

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

  Rule: Writers don't work on a finished goal, or delete a question's Lean statement and proof

    Read from main as it is now: a goal finished since the change started is finished, and one a
    maintainer reopened since is open again. PhyslibArena's tasks, which a maintainer approves, may
    still change a finished goal, and remove a question with its files.

    Scenario: A change for a finished question fails
      Given the question "q1" is finished on main
      And a change for the question "q1" that changes "Questions/q1/Evidence/Basic.md"
      When the reviewer checks what it touches
      Then it fails, saying the question is finished

    Scenario: A maintainer may still edit a finished question on PhyslibArena
      Given the question "q1" is finished on main
      And a maintainer edits the question "q1" on PhyslibArena
      When the reviewer checks what it touches
      Then nothing is wrong

    Scenario: A writer's change can't delete a question's Challenge.lean
      Given a change for the question "q1" that deletes "Questions/q1/Evidence/Challenge.lean"
      When the reviewer checks what it touches
      Then it fails, saying only a maintainer can delete it

    Scenario: A maintainer removing a question deletes its Lean files with it
      Given a maintainer removes the question "q1" on PhyslibArena, with its evidence
      When the reviewer checks what it touches
      Then nothing is wrong

  Rule: Claims on a question, direction or paper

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

    Scenario: A claimed change sent back after its last revision is abandoned
      Given a writer's claimed change was sent back 9 times
      Then the claim is out of revisions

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

    Scenario: A change made on an older main is submitted once it passes CI merged into the latest main
      Given a change that passed review
      And it was made on an older main
      And Gerrit can merge it
      And merged into the latest main, it builds and passes CI
      When the reviewer tries to submit it
      Then it is submitted

    Scenario: A change that no longer builds with the latest main is sent to its writer
      Given a change that passed review
      And it was made on an older main
      And Gerrit can merge it
      And merged into the latest main, it no longer builds
      When the reviewer tries to submit it
      Then it is not submitted
      And the reviewer says it can't merge, as it no longer builds with main

    Scenario: While main itself doesn't build, a change made on an older main waits
      Given a change that passed review
      And it was made on an older main
      And Gerrit can merge it
      And main itself doesn't build
      When the reviewer tries to submit it
      Then it is not submitted
      And the reviewer says it waits until main builds again

    Scenario: A change made on the latest main is submitted even while main doesn't build, as it may fix it
      Given a change that passed review
      And Gerrit can merge it
      And main itself doesn't build
      When the reviewer tries to submit it
      Then it is submitted

    Scenario: Updates don't use up revisions
      Given a writer's claimed change was sent back 6 times, then passed review
      And it couldn't merge, and its update was sent back
      Then the claim has 2 revisions and 3 updates left

    Scenario: After 4 updates, a change that still can't merge is abandoned
      Given a change that passed review and has had 4 updates since
      And Gerrit can't merge it, because it conflicts in "PhyslibFrontier.lean"
      When the reviewer tries to submit it
      Then the reviewer abandons it, as it has had all 4 updates

  Rule: When the reviewer can't finish a review

    A review cut short by a problem on the reviewer's side (Docker, the server's disk, the dependency
    download, Gerrit, the AI provider) isn't the change's fault: it is tried again after 10 minutes,
    an hour, then every 6 hours, up to 8 times, and the change is never voted on for it. A crash is
    tried again the same way, up to 3 times. After the last attempt the reviewer says, with no vote,
    that a person needs to look. A `recheck` comment then asks for the patch set to be reviewed again.

    Scenario: A problem on the reviewer's side is tried again later, with no vote
      Given a change whose review is cut short because downloading its dependencies failed
      When the reviewer reviews it
      Then nothing is posted on the change
      And it is tried again after 10 minutes, and not before

    Scenario: Each attempt waits longer
      Given a change whose review is cut short because downloading its dependencies failed
      When the reviewer reviews it 3 times
      Then it is tried again after 360 minutes, and not before

    Scenario: After its last attempt the reviewer says a person needs to look, with no vote
      Given a change whose review is cut short because downloading its dependencies failed
      When the reviewer reviews it 8 times
      Then it says, with no vote, that the problem is on the reviewer's side and a person needs to look

    Scenario: Docker failing to start a step is the reviewer's problem, not the change's
      Given a sandbox step that Docker couldn't start
      When the step runs
      Then the review is cut short by a problem on the reviewer's side

    Scenario: A maintainer's recheck reviews the patch set again, once
      Given a change the reviewer gave up on
      And a member of Certified Reviewers commented "Recheck" on it
      When the reviewer looks at the change twice
      Then the patch set is reviewed again, once

    Scenario: The change's owner may recheck a patch set that got no vote
      Given a change the reviewer gave up on
      And the change's owner commented "recheck" on it
      When the reviewer looks at the change
      Then the patch set is reviewed again, once

    Scenario: The change's owner can't recheck a patch set that was voted on
      Given a change the reviewer sent back
      And the change's owner commented "recheck" on it
      When the reviewer looks at the change
      Then the patch set isn't reviewed again

    Scenario: A recheck from before the last verdict doesn't count
      Given a change the reviewer gave up on
      And a member of Certified Reviewers had commented "recheck" on it before that
      When the reviewer looks at the change
      Then the patch set isn't reviewed again

  Rule: An update doesn't cut a review short

    An update restarts the reviewer by asking it to stop. It finishes the review under way, starts
    no other, and then stops; Docker waits up to 45 minutes for it (compose.yaml), and the update
    waits with it.

    Scenario: Asked to stop during a review, the reviewer finishes it and then stops
      Given two changes waiting for review
      And the reviewer is asked to stop during the first one's review
      When the reviewer runs
      Then it finishes reviewing the first change
      And it stops without starting on the second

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

  Rule: A verdict can be reproduced, and a block explained, from what the reviewer keeps

    Every verdict names the PhyslibFrontier-meta commit the reviewer ran (its prompts, handbooks, CI
    scripts and settings). The reviewer keeps one record per reviewed patch set on its server, in
    /data/reviews: the security check's decision and reason, each handbook page's score, the model
    and how long each stage took. A block's reason is never posted.

    Scenario: Every verdict names the rules it was reviewed by
      Given a review in which the model answered
      And the reviewer runs PhyslibFrontier-meta at commit "0123456789abcdef0123"
      When the reviewer posts its verdict
      Then the verdict says "Rules: PhyslibFrontier-meta@0123456789ab", just before naming the model

    Scenario: The reason for a block is kept on the server, not posted
      Given a review whose security check blocked the change, saying "it reads the reviewer's secrets"
      When the reviewer posts its verdict
      Then the review's record on the server holds that reason
      And the verdict doesn't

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

    Scenario: The reviewer runs them on the change as git holds it, before the AI security check
      Given a change whose Lean file contains "#eval 1 + 1", as git holds it
      When the reviewer checks it before the AI security check
      Then it fails before anything is built, naming "`#eval`"

    Scenario: The version bump may change a dependency's rev
      Given a change for the task "bump" that changes Physlib's rev in lakefile.toml
      When the reviewer runs the static security checks
      Then the static security checks find nothing

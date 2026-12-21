# What the writer does, situation by situation. Every step here is checked by
# Writer/tests/test_behaviour.py (run from Writer/: python3 -m unittest discover -s tests),
# against the writer's real code, with Gerrit and the agent replaced. When the
# writer's behaviour changes, change this file in the same pull request.

Feature: What the writer does

  The writer makes changes to PhyslibFrontier with an AI agent and sees them through review.
  Each round it first looks for a change that needs work, and only then chooses new work.
  "I" am the person running the writer; changes are mine unless they say otherwise.

  Rule: A change that needs work comes before new work

    Scenario: My change the reviewers sent back is revised
      Given my change was sent back by the reviewers
      When the writer looks for a change to work on
      Then it picks that change

    Scenario: My change that passed review and can merge is left alone
      Given my change passed review
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: My change that passed review but can't merge is brought up to date
      Given my change passed review
      And the reviewer said it can't merge because main moved on
      When the writer looks for a change to work on
      Then it picks that change

    Scenario: A change the security check blocked is left for a person
      Given my change was blocked by the security check
      When the writer looks for a change to work on
      Then it picks nothing

  Rule: Choosing new work

    Scenario: A task is chosen at random among those with free work
      Given there is an open question, a direction and a paper, none of them claimed
      When the writer chooses a task
      Then it may choose a question, a direction, a paper, a clean-up or an attribution

    Scenario: A finished question is never chosen at random
      Given the only question is finished
      When the writer chooses a task
      Then it never chooses a question

    Scenario: Finished goals of every kind are left out
      Given the only question, direction and paper are all finished
      When the writer chooses a task
      Then it never chooses a question, a direction or a paper

    Scenario: A solved question is still chosen until it is marked finished
      Given the only question is solved
      When the writer chooses a task
      Then it may choose a question, a direction, a paper, a clean-up or an attribution

    Scenario: Work someone else has claimed is left out
      Given every question is claimed by another writer
      When the writer chooses a task
      Then it never chooses a question

    Scenario: A writer holding as many claims as it may takes no more
      Given I already hold 2 claims
      When the writer chooses a task
      Then it never chooses a question, a direction or a paper

  Rule: One writer per question, direction or paper

    Scenario: Someone else's change for a question is never revised by me
      Given another writer's change for a question was sent back
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: A claimed change is revised only while its claim stands
      Given my claimed change was sent back
      And its claim has lapsed
      When the writer looks for a change to work on
      Then it picks nothing

  Rule: Coming back to a claim that lapsed

    Scenario: A claim lapses before any work was uploaded
      Given my claim on a direction lapsed with only its empty patch set uploaded
      Then the writer may not come back to it

    Scenario: A claim lapses after the reviewers sent the change back
      Given my claim on a direction lapsed after its change was sent back
      Then the writer may come back to it

    Scenario: A claim lapses after the change passed but couldn't merge
      Given my claim on a direction lapsed after its change passed review but couldn't merge
      Then the writer may come back to it

  Rule: Limits

    Scenario: A change gets at most 8 patch sets before it passes review
      Given my change has had 8 patch sets, all sent back
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: Updates after a passing review don't count toward that limit
      Given my change was sent back 7 times, then passed review
      And the reviewer said it can't merge because main moved on
      When the writer looks for a change to work on
      Then it picks that change

    Scenario: A change gets at most 4 updates after it first passed review
      Given my change passed review and has had 4 updates since
      And the reviewer said it can't merge because main moved on
      When the writer looks for a change to work on
      Then it picks nothing

  Rule: Every new patch set is made on the latest main

    Scenario: A change with no conflicts lands on the latest main
      Given a patch set made on an older main
      And main has moved on without touching the same lines
      When the writer brings the change up to date
      Then the change sits on the latest main with no conflicts

    Scenario: Two changes adding imports to the root file are merged by the writer
      Given a patch set that adds an import to PhyslibFrontier.lean
      And main has moved on, adding another import next to it
      When the writer brings the change up to date
      Then the root file has both imports, sorted, and nothing is left to resolve

    Scenario: Any other conflict is left marked for the agent
      Given a patch set that edits a line
      And main has moved on, editing the same line
      When the writer brings the change up to date
      Then that file is left with conflict markers for the agent to resolve

  Rule: Giving up on a change

    Scenario: The agent stops without submitting once: the change is tried again
      Given the agent stopped without submitting on a patch set
      Then the writer tries that patch set again

    Scenario: The agent stops without submitting twice: the writer gives up
      Given the agent stopped without submitting on a patch set, twice
      Then the writer gives up on that patch set

    Scenario: The agent may abandon my change when bringing it up to date left conflicts
      Given bringing my change up to date left conflicts
      Then the agent is offered the abandon tool

    Scenario: The agent may not abandon someone else's change
      Given bringing another writer's change up to date left conflicts
      Then the agent is not offered the abandon tool

    Scenario: No abandon tool when nothing conflicts
      Given bringing my change up to date left no conflicts
      Then the agent is not offered the abandon tool

    Scenario: Someone else's change the writer gave up on is left to its owner
      Given another writer's change was sent back, after passing the security check
      And this writer gave up on it
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: A change that keeps failing the CI checks is not uploaded
      Given the CI checks will keep failing on the agent's change
      When the agent keeps submitting it
      Then the writer stops after 4 attempts
      And the change is not uploaded

    Scenario: A change that passes the CI checks but not the self-review is uploaded as it stands
      Given the CI checks will pass, but the self-review will keep finding the same points
      When the agent keeps submitting it
      Then the writer stops after 4 attempts
      And the change is uploaded for review

  Rule: Taking over someone else's change

    Scenario: Only once its latest patch set passed the security check
      Given another writer's change was sent back before the security check ran
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: A change that passed the security check may be taken over
      Given another writer's change was sent back, after passing the security check
      When the writer looks for a change to work on
      Then it picks that change

  Rule: Only code I uploaded, or that passed the security check, runs on my computer

    Anyone may upload a patch set to any open change, so my change's latest patch set may not be mine.

    Scenario: My change with my own latest patch set is revised before the security check ran
      Given my change was sent back before the security check ran
      When the writer looks for a change to work on
      Then it picks that change

    Scenario: My change with someone else's latest patch set waits for the security check
      Given my change was sent back before the security check ran, its latest patch set uploaded by someone else
      When the writer looks for a change to work on
      Then it picks nothing

    Scenario: Asked for by number, it is refused too
      Given my change was sent back before the security check ran, its latest patch set uploaded by someone else
      When I ask the writer to revise it with --change
      Then it refuses, saying that patch set hasn't passed the security check

    Scenario: Once that patch set passed the security check, it is revised
      Given my change was sent back after passing the security check, its latest patch set uploaded by someone else
      When the writer looks for a change to work on
      Then it picks that change

  Rule: The agent reads feedback only from the reviewers, the change's owner and me

    Anyone may comment on a change, and the agent would take what they wrote as directions.

    Scenario: A stranger's messages and comments are left out
      Given my change was sent back, with feedback from the reviewer, from me and from a stranger
      When the writer gathers the feedback for the agent
      Then the agent reads the reviewer's feedback and mine
      And not the stranger's

    Scenario: On someone else's change, its owner's feedback is read too
      Given someone else's change was sent back, with feedback from the reviewer, from its owner and from a stranger
      When the writer gathers the feedback for the agent
      Then the agent reads the reviewer's feedback and its owner's
      And not the stranger's

  Rule: Working on one question with --loop

    `work --loop --question ID` keeps working on that one question (likewise `--direction ID` or
    `--paper ID`): it sees each change through review, then makes the next.

    Scenario: With no change open for it, the writer makes one and sees it through
      Given I run the writer with --loop on the question "q1"
      And I have no open change for "q1"
      When the writer starts its next round
      Then it makes a new change for "q1"
      And it waits for the review of that change, instead of stopping

    Scenario: My open change for it is seen through before anything new
      Given I run the writer with --loop on the question "q1"
      And my change for "q1" is in review
      When the writer starts its next round
      Then it makes no new change
      And it waits for the review of that change, instead of stopping

    Scenario: A change sent back is revised, then seen through again
      Given I run the writer with --loop on the question "q1"
      And my change for "q1" is in review
      And the reviewers will send it back, then pass it, and it will merge
      When the writer starts its next round
      Then it revises that change
      And the loop goes on to make the next change

    Scenario: After an abandoned change, the writer starts afresh
      Given I run the writer with --loop on the question "q1"
      And my change for "q1" is in review
      And it will be abandoned
      When the writer starts its next round
      Then the loop goes on to make the next change

    Scenario: A change that needs a person stops the loop
      Given I run the writer with --loop on the question "q1"
      And my change for "q1" is in review
      And the security check will block it
      When the writer starts its next round
      Then the loop stops, saying the change needs a person

    Scenario: A solved question is still worked on, to improve its answer
      Given I run the writer with --loop on the question "q1"
      And I have no open change for "q1"
      And "q1" has its Solution.lean on main
      When the writer starts its next round
      Then it makes a new change for "q1"
      And the loop goes on to make the next change

  Rule: The size of a change

    About 500 lines added is the rough upper limit for a change. Everything added counts, except the
    scratchpad. It isn't enforced: a clean-up that moves code may need to go over.

    Scenario: Checking the change reports its size
      Given my change adds 120 lines and deletes 10
      When the agent runs check
      Then it is told the change adds 120 lines and deletes 10
      And it is not asked to leave anything out

    Scenario: Past about 500 lines, the agent is asked to leave the rest for the next change
      Given my change adds 640 lines and deletes 0
      When the agent runs check
      Then it is asked to leave the rest for the next change

    Scenario: A change over the limit can still be submitted
      Given my change adds 900 lines and deletes 0
      When the agent submits it
      Then it is submitted

    Scenario: The scratchpad doesn't count toward the size
      Given a change that adds 3 lines of Lean and 5 lines to its scratchpad
      Then its size is 3 lines added

  Rule: A problem on this computer stops the round, instead of going to the agent

    Docker failing, its disk filling up, or the dependency download failing is nothing the agent's change
    can fix. The writer stops the round (releasing a claim it made for it) and says what is wrong.

    Scenario: Docker failing under a command is not the agent's to fix
      Given Docker will fail to start the sandbox
      When the agent runs a command
      Then the agent is told to stop, as the problem isn't in its change
      And the round stops with that problem, whatever the agent submits

    Scenario: Without --loop, the writer says what is wrong and stops
      Given a round will stop because Docker's disk is full
      When I run the writer's work command
      Then it says Docker's disk is full, and stops

    Scenario: With --loop, the writer waits half an hour before the next round
      Given a round will stop because Docker's disk is full
      When I run the writer's work command with --loop
      Then it says Docker's disk is full, and waits 30 minutes before the next round

  Rule: Downloaded dependencies take only the disk they need

    Scenario: A download that wouldn't fit on Docker's disk isn't started
      Given Docker's disk has 9 GB free
      When the writer prepares the dependencies of a new version
      Then it stops, saying "Docker's disk has 9 GB free; the download needs about 15 GB."
      And nothing is downloaded

    Scenario: Only the 2 versions used last are kept
      Given the dependencies of 3 other versions were downloaded before
      When the writer prepares the dependencies of a new version
      Then it downloads them
      And only the new version and the one used last before it are kept

    Scenario: Dependencies whose Docker volume is gone are downloaded again
      Given this version's dependencies were downloaded, but their Docker volume has since been removed
      When the writer prepares the dependencies of this version
      Then it downloads them

    Scenario: Dependencies already downloaded are used as they are
      Given this version's dependencies were downloaded
      When the writer prepares the dependencies of this version
      Then nothing is downloaded

  Rule: Check runs the reviewer's static security checks first

    Scenario: When the static security checks fail, nothing is built
      Given the static security checks will fail on my change
      When the writer runs the reviewers' CI
      Then nothing is built

    Scenario: When they pass, the build and the other CI scripts follow
      Given the static security checks will pass on my change
      When the writer runs the reviewers' CI
      Then the static security checks run first, then the build, then the other CI scripts

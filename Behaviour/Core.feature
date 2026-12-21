# What the Core does, situation by situation. Every step here is checked by
# Core/tests/test_behaviour.py (run from the repository root: python3 -m unittest discover -s Core/tests),
# against project.config (the rules Gerrit applies) and the status page's real code. When the Core's
# behaviour changes, change this file in the same pull request.

Feature: What the Core does

  The Core is the Gerrit server that holds PhyslibFrontier and its pending changes. It never runs
  submitted code: it decides who may do what, and when a change may merge, from project.config.
  Its public status page reports on it.

  Rule: Who may do what

    Scenario: Anyone may read everything, without signing in
      Then anonymous visitors may read every branch and change

    Scenario: Anyone signed in may upload a change for review
      Then anyone signed in may upload changes for review to main

    Scenario: Nobody may push straight to main
      Then no one may push to main directly

    Scenario: A change is a single commit
      Then nobody may upload a merge commit

    # The votes and submit are exclusive on main, so Gerrit's default grants to every signed-in user
    # (Code-Review -1..+1) don't apply. Adding a patch set to someone else's change stays open: writers
    # take over stalled changes that way, so the reviewer checks who uploaded each patch set.
    Scenario: Only the reviewer servers may vote, merge and abandon
      Then only Certified Reviewers may vote on "Verified", "Security-Check" and "Code-Review"
      And only Certified Reviewers may submit
      And only Certified Reviewers may abandon a change they don't own

  Rule: When a change can merge

    Scenario: Each label runs from -1 to +1
      Then "Verified", "Security-Check" and "Code-Review" each take -1, 0 or +1

    Scenario: A change with +1 on all three labels can merge
      Given a change with "Verified" +1, "Security-Check" +1 and "Code-Review" +1
      Then it can be submitted

    Scenario: A missing vote stops it
      Given a change with "Verified" +1 and "Security-Check" +1
      Then it can't be submitted

    Scenario: A single -1 blocks it, whatever else it has
      Given a change with "Verified" +1, "Security-Check" +1 and "Code-Review" +1
      And someone also voted "Code-Review" -1
      Then it can't be submitted

    Scenario: A new patch set starts with no votes, unless its code is unchanged
      Then votes on "Verified", "Security-Check" and "Code-Review" carry over only to a patch set with the same code

    Scenario: Unresolved comments don't block merging
      Then unresolved comments are not a requirement for submitting

  Rule: The status page

    Scenario: It reports healthy only when every check passes
      Given the status checks are all passing but one, which failed
      Then the health check answers that attention is needed

    Scenario: A check that's switched off doesn't count against it
      Given the status checks are all passing but one, which is switched off
      Then the health check answers healthy

    Scenario: It never uses a list of changes that moved while being read
      Given Gerrit returns the same change on two pages while the status page reads them
      Then the status page rejects that list rather than count it

    Scenario: Its figures never show review text or who reviewed
      Given a change whose review text says "PRIVATE-REVIEW-WORDS", reviewed by account 424242
      When the status page computes its figures
      Then neither "PRIVATE-REVIEW-WORDS" nor "424242" appears in them

# 16: The access tokens page

Date: 2027-01-01. Issue #185.

## In plain words

To let Claude read PulseCheck, you need a token: a long secret that stands in for your login.
Until now, making one took terminal commands, and getting them right took the owner most of an
afternoon (and a password reset). Now there's a page: name the token, choose whether it can only
look or also change things, and copy it, along with the exact command that connects Claude Code.
The page also lists your tokens, says when each was last used, and revokes any of them.

## Plan

One page in the side navigation (it moves into the profile menu with #180), built on the routes
from build log 14: make, list, revoke. Nothing new on the server.

## What was done, why and how

- **Making a token:** a name, Read only (the default, described as "enough for asking Claude
  what's down") or Read and write, and an expiry of 30 days, 90 days or 1 year.
- **Shown once, with what to do next:** the token with a Copy button and a plain warning that it
  can't be shown again, and, folded underneath, the `claude mcp add` command with the token and
  this PulseCheck's address filled in. The token is forgotten when you press "Done" or leave the
  page.
- **The list:** name, access, the first characters, when it was made, when it was last used
  ("never used" is how you spot a token nobody needs), and when it expires. Revoked tokens aren't
  shown; expired ones are faded and listed last. Revoking asks first.
- **Words over precision:** times in the list are rough ("last used 1 h ago", "expires in 89
  days"); the first draft said "89 d 21 h", which is more than anyone needs.
- **Demo:** the page works with `?demo`; making and revoking are off, said in a quiet note rather
  than a red error.
- **Tests:** 5 new web tests (route, wording, which tokens are listed, the command, rough times).
  Screenshots at desktop and a true phone width caught a red demo warning, an empty status line
  leaving a gap, and cramped option text; all fixed before review.

## What was learned

- The owner's own setup shows why the page matters: the list immediately showed two "Claude Code"
  tokens, one "never used", left over from the failed terminal attempt.
- Node's test run formats dates in its own locale ("Dec 30"); the page uses each reader's, so the
  test accepts either order.

## Questions you could be asked

**Why show the token only once?**
PulseCheck keeps only a SHA-256 of it. It can check a token but never show it again, so a copy of
the database gives nobody a working token.

**Why is read-only the default?**
An assistant holding a token acts as you. Most uses only need to look; a token that can't change
anything is the safe starting point.

**Why include the Claude Code command on the page?**
The hard part of connecting the MCP server wasn't the token, it was the command around it. Filling
it in removes the step where people went wrong.

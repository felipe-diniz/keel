# Genres

Read when you write interface, error, guide, release note, message, ad, post, video or game text.

Each genre has a reader in a different moment. Start from what the person is doing when the text arrives. Codes such as
P2 are in [patterns](patterns.md).

| Text | The reader is... | What weighs most |
|---|---|---|
| button, label | about to click | the action and the object; the same thing has the same name everywhere |
| error, warning | in the middle of something else | what happened, then what to do now |
| empty screen | lost | the next step, in one line |
| guide, help | learning a rule | the rule, then an example; one rule per paragraph |
| release note | passing by | one change per item, told by what the person notices |
| e-mail, notification | deciding whether to open | who it is from and what changed, in the first words |
| group or chat message, ad | seeing it among 20 others | the thing, the price, the place; no shop-window adjectives |
| reply to a comment | waiting for a person | the answer to that question, in that person's words |
| title, first line of a post | deciding whether to stop | the situation or the question; the next line does not repeat it |
| narration, hook | thumb on the screen | the strange fact or the number in the first sentence |
| on-screen caption | reading for a second | about six words |
| public site | never used the product | what it does, in the visitor's words |

## Interface and errors

- An error has a way out. State only a path that exists: "Esse código não funciona. Confira ou peça outro."
- The machine does not speak (P17): "precisa de", not "pede"; "shows", not "says".
- Text that states a result ("Sent") appears only when it happened.
- Structure of errors, empty states and confirmations: the `product-ui` skill.

## Guides and release notes

- Talk to the person, say the rule, show the example. Internal words (service, flag, queue, endpoint) don't leave the
  team.
- A number when the number is the news, not the formula behind it.
- An item with a colon and a list after it is usually two items.

## Games

The player is choosing, fighting or walking past. Read the real effect in the code or the data, never in the old text.

| Text | Rule |
|---|---|
| ability, item | the effect first: what, on whom, how far, how long, with the number. Then at most one line of the world, which can be cut |
| same mechanic | same word in every description: "heals", "slows by 20%", "a shield that absorbs damage" |
| enemy attack | what to avoid: "Leave the strip in front of it" |
| quest objective | one sentence: what, how many, where, for whom. The mystery is never in what to do |
| quest dialogue | the reason, in the voice of who asks; the objective does not repeat it |
| turn-in | the reaction of who receives; the easiest place to fall into P4 |
| street call | what they sell, in the first sentence; an exclamation mark fits |
| character line | starts from what they are doing now; each one has a trade, a habit, a sentence length |
| bestiary, place | what it is, where, what it does; the origin only when it matters |
| tutorial | one action per message, shown when it is needed |
| defeat | what happened and the next try; no blame, no mockery. With no try left, when or how to play again, if that exists |

Read the whole chain before changing one line: it may answer another.

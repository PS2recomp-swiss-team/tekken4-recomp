# Tekken 4 Online 0.1.7 (beta)

Play online from Tekken 4's own launcher. Set keys and controllers, join a room or try Ranked.
This beta fixes picture seams, limits movie audio buffering and keeps controller ports stable.
Alt+Enter no longer presses Start. Some stages run faster in tests. Speed depends on your PC.

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.7-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `OpenRecomp-Tekken4-v0.1.7.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

Updating from 0.1.6? Update OpenRecomp-FGC to 0.1.10 first, then Tekken 4. Your settings stay.

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA ISO (SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.

Both players must update and rebuild before playing online.
In this launcher, closing the game during a **Ranked** fight counts as a loss, as in T5DR Online. A crash does not.
One click on the X now closes the game window. Before, the game sometimes ignored it.
The other game now notices a closed window at once. Before, it stood still for 20 seconds.

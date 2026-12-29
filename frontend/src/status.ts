import { api, STATUS_LABELS, type Application, type Status } from "./api";
import { toast } from "./components/ui";
import { celebrate } from "./motion";

interface MoveOptions { date?: string; note?: string; at?: { x: number; y: number } }

/** Record a status change and offer to undo it. ``onChange`` gets the saved application, and again if it's undone.
 *  Rejects if the change couldn't be saved. */
export async function moveStatus(before: Application, status: Status, onChange: (a: Application) => void,
  { date, note, at }: MoveOptions = {}): Promise<void> {
  onChange(await api.setStatus(before.id, status, date, note));
  if (status === "offer" && before.status !== "offer") celebrate(at?.x, at?.y);
  toast(status === before.status ? `${before.company}: update saved` : `${before.company}: ${STATUS_LABELS[status]}`, {
    icon: status === "offer" ? "trophy" : "check",
    action: {
      label: "Undo",
      run: () => {
        api.restore(before).then(
          (restored) => { onChange(restored); toast(`${before.company}: back to ${STATUS_LABELS[before.status]}`, { icon: "restore" }); },
          (err: Error) => toast(`Couldn't undo: ${err.message}`, { icon: "alert" }),
        );
      },
    },
  });
}

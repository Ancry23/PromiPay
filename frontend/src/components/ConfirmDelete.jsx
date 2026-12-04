import { useId } from "react";
import Modal from "./Modal";

export default function ConfirmDelete({ title, children, busy, onCancel, onConfirm }) {
  const titleId = useId();
  const descriptionId = useId();
  return (
    <Modal titleId={titleId} descriptionId={descriptionId} busy={busy} onClose={onCancel}>
      <h3 id={titleId}>{title}</h3>
      <p className="muted" id={descriptionId}>{children}</p>
      <div className="actions-row">
        <button className="secondary-button" type="button" onClick={onCancel} disabled={busy} data-initial-focus>
          Annulla
        </button>
        <button className="danger-button" type="button" onClick={onConfirm} disabled={busy}>
          Conferma eliminazione
        </button>
      </div>
    </Modal>
  );
}

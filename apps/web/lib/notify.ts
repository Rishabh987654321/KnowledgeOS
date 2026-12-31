import { Toast } from "@base-ui/react/toast";

export const toasts = Toast.createToastManager();

/** A short message that something worked. Errors stay next to what caused them instead. */
export function notify(title: string) {
  toasts.add({ title, timeout: 4000 });
}

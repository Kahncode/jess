// The whole page of an item, at /projects/<id>: back goes to the list with it open.

import { useNavigate } from "@tanstack/react-router";

import { useItemOnScreen } from "@/shell/chats-context";
import { useFinish } from "../use-finish";
import { ItemPage } from "./page";

export function WholePage({ itemId }: { itemId: string }) {
  const navigate = useNavigate();
  const finish = useFinish();
  useItemOnScreen(itemId);
  return (
    <ItemPage
      key={itemId}
      id={itemId}
      mode="full"
      finish={finish}
      onOpen={(id) => void navigate({ to: "/projects/$itemId", params: { itemId: id } })}
      onBack={() => void navigate({ to: "/projects", search: { open: itemId } })}
    />
  );
}

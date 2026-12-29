import { definePlugin, routerHook } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { FaSlidersH } from "react-icons/fa";
import { Panel, SETUP } from "./Panel";
import { Setup } from "./Setup";
import { followGame } from "./api";

export default definePlugin(() => {
  routerHook.addRoute(SETUP, () => <Setup />);
  const stopFollowing = followGame();
  return {
    name: "DummyMixer",
    titleView: <div className={staticClasses.Title}>DummyMixer</div>,
    content: <Panel />,
    icon: <FaSlidersH />,
    onDismount() {
      stopFollowing();
      routerHook.removeRoute(SETUP);
    },
  };
});

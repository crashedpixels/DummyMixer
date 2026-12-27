import { definePlugin, routerHook } from "@decky/api";
import { staticClasses } from "@decky/ui";
import { FaSlidersH } from "react-icons/fa";
import { Panel, SETUP } from "./Panel";
import { Setup } from "./Setup";

export default definePlugin(() => {
  routerHook.addRoute(SETUP, () => <Setup />);
  return {
    name: "DummyMixer",
    titleView: <div className={staticClasses.Title}>DummyMixer</div>,
    content: <Panel />,
    icon: <FaSlidersH />,
    onDismount() {
      routerHook.removeRoute(SETUP);
    },
  };
});

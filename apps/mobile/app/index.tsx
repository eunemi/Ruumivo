import { Redirect } from "expo-router";

/**
 * Entry route navigating directly into the development tab shell.
 * Authentication routing guards will be wired in the subsequent mobile auth milestone.
 */
export default function IndexRoute() {
  return <Redirect href="/(tabs)" />;
}

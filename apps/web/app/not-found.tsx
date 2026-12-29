import { Centered, TextLink } from "@/components/centered";

export default function NotFound() {
  return (
    <Centered
      title="Page not found"
      intro="It doesn't exist, or your account doesn't have access to it."
    >
      <TextLink href="/start">Go to your organization</TextLink>
    </Centered>
  );
}

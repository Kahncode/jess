// What sits beside a card, in the Inbox and in a chat about it: each aside knows the cards it is for, and draws nothing
// for the others.

import { ImportAside } from "@/routes/imports/part-in-inbox";
import { AddedAside } from "@/routes/inbox/added-card";
import { AccountAside } from "@/routes/inbox/account-card";
import { ChangeAside } from "@/routes/inbox/change-card";
import { HomeRouteAside } from "@/routes/inbox/home-route-aside";
import { KitAside } from "@/routes/inbox/kit-card";
import { CleanupAside } from "@/routes/inbox/backup-cards";
import { EffectAside } from "@/routes/inbox/effect-cards";
import { LearningAside } from "@/routes/inbox/learning-cards";
import { OwnRuleAside } from "@/routes/inbox/own-rule";
import { MailAside } from "@/routes/inbox/mail-aside";
import { ModelAside } from "@/routes/inbox/model-aside";
import { PlanAside } from "@/routes/inbox/plan-cards";
import { ThreadAside } from "@/routes/inbox/thread-aside";
import { TimeOffRulesAside } from "@/routes/inbox/time-off-rules";
import { TimeAside } from "@/routes/inbox/beside";
import { TripAside } from "@/routes/inbox/trip-cards";
import { UpdateAside } from "@/routes/inbox/update-card";
import { WorkAside } from "@/routes/inbox/work-cards";
import { ReviewAside } from "@/routes/review/aside";
import type { Card } from "@/routes/inbox/data";

export function CardAsides({ card }: { card: Card }) {
  return (
    <>
      <UpdateAside card={card} />
      <KitAside card={card} />
      <TimeAside card={card} />
      <TripAside card={card} />
      <PlanAside card={card} />
      <ReviewAside card={card} />
      <ModelAside card={card} />
      <HomeRouteAside card={card} />
      <LearningAside card={card} />
      <ChangeAside card={card} />
      <OwnRuleAside card={card} />
      <TimeOffRulesAside card={card} />
      <AddedAside card={card} />
      <ImportAside card={card} />
      <CleanupAside card={card} />
      <AccountAside card={card} />
      <EffectAside card={card} />
      <MailAside card={card} />
      <ThreadAside card={card} />
      <WorkAside card={card} />
    </>
  );
}

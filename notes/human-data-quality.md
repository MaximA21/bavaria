---
title: Thinking about High-Quality Human Data
author: Lilian Weng
published: 2024-02-05
source: https://lilianweng.github.io/posts/2024-02-05-human-data-quality/
planted: 2026-12-10
tended: 2026-12-10
stage: seedling
takeaway: Label quality is a design problem. Choose and model your raters, treat disagreement as signal, then let training dynamics point at the bad labels.
---

## TL;DR

Good human labels do not come for free. They come from task design, rater selection and training, and a careful way to combine many answers. Disagreement between raters is often real information, not noise. Once a model trains on the data, its training behaviour can show which labels are probably wrong.

## Key ideas

- **Two levers for quality:** the raters (who labels, how, and how you combine answers) and the model (what training reveals about each example).
- **Crowds can match experts**, but only if you find and down-weight careless raters.
- **Disagreement is often legitimate.** On subjective tasks, two careful raters can both be right.
- **Two annotation paradigms:** *descriptive* (capture the spread of views) and *prescriptive* (enforce one rule set). Pick one on purpose, before you write the guidelines.
- **Model individual raters** instead of forcing one gold label, when the disagreement itself matters.
- **Training dynamics find label errors:** examples the model keeps forgetting or fails to fit with a margin are candidates for relabelling.

## Methods to remember

- **Cohen's kappa:** agreement between two raters, corrected for chance. `κ = (pₒ − pₑ) / (1 − pₑ)`, where pₒ is the observed agreement and pₑ the agreement expected by chance.
- **MACE** (Hovy et al., 2013): learns a competence score per rater, so spammers get low weight when answers are combined.
- **Descriptive vs prescriptive annotation** (Röttger et al., 2022).
- **Disagreement deconvolution** (Gordon et al., 2021): separates real disagreement from rater error, to get honest evaluation numbers.
- **Jury learning** (Gordon et al., 2022): models each rater, then lets you choose whose views the final prediction should reflect.
- **Influence functions** (Koh & Liang, 2017): estimate how one training example changes the test loss, without retraining.
- **Data maps** (Swayamdipta et al., 2020): plot each example by the model's confidence and its variability over epochs. The regions are easy, ambiguous and hard; hard examples are often mislabelled.
- **Forgetting events** (Toneva et al., 2019): count how often an example goes from correct to wrong during training.
- **AUM, area under the margin** (Pleiss et al., 2020): the margin between the assigned label's logit and the largest other logit, averaged over training. Low or negative AUM suggests a wrong label.
- **Noisy cross-validation** (Chen et al., 2019): train on one half, predict the other half, and keep only the labels the model agrees with.

## Open questions

- When is descriptive annotation worth the extra cost for evaluation sets?
- Do AUM and data maps still work for generative models, where there is no single label?

## Read next

- Röttger et al., 2022: the two annotation paradigms.
- Pleiss et al., 2020: AUM.
- Swayamdipta et al., 2020: data maps.

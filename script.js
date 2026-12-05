(() => {
  "use strict";

  const frameCount = 150;
  const frameDirectory = "Product_disassembly_animation_c250bee6-ezgif-split";
  const framePath = (frame) =>
    `${frameDirectory}/ezgif-frame-${String(frame).padStart(3, "0")}.jpg`;
  const header = document.querySelector(".site-header");
  const nav = document.querySelector(".primary-nav");
  const menuToggle = document.querySelector(".menu-toggle");
  const sequence = document.querySelector(".sequence");
  const canvas = document.querySelector(".sequence-canvas");
  const context = canvas?.getContext("2d", { alpha: false });
  const sequenceFallback = sequence?.querySelector(".sequence-fallback");
  const mobileNavigation = window.matchMedia("(max-width: 820px)");
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  if (header) {
    const updateHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 24);
    };
    updateHeader();
    window.addEventListener("scroll", updateHeader, { passive: true });
  }

  if (menuToggle && nav) {
    const setMenuOpen = (open, restoreFocus = false) => {
      menuToggle.setAttribute("aria-expanded", String(open));
      menuToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
      nav.classList.toggle("is-open", open);
      document.body.classList.toggle("menu-open", open);
      nav.inert = mobileNavigation.matches && !open;

      if (open) nav.querySelector("a")?.focus();
      else if (restoreFocus) menuToggle.focus();
    };

    nav.inert = mobileNavigation.matches;
    menuToggle.addEventListener("click", () => {
      setMenuOpen(menuToggle.getAttribute("aria-expanded") !== "true");
    });

    nav.addEventListener("keydown", (event) => {
      if (event.key !== "Tab" || !mobileNavigation.matches) return;
      const links = [...nav.querySelectorAll("a")];
      const firstLink = links[0];
      const lastLink = links.at(-1);
      if (event.shiftKey && document.activeElement === firstLink) {
        event.preventDefault();
        lastLink?.focus();
      } else if (!event.shiftKey && document.activeElement === lastLink) {
        event.preventDefault();
        firstLink?.focus();
      }
    });

    nav.addEventListener("click", (event) => {
      if (event.target.closest("a")) setMenuOpen(false);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menuToggle.getAttribute("aria-expanded") === "true") {
        setMenuOpen(false, true);
      }
    });

    window.addEventListener("resize", () => {
      if (!mobileNavigation.matches) setMenuOpen(false);
      else nav.inert = menuToggle.getAttribute("aria-expanded") !== "true";
    });
  }

  if (nav && "IntersectionObserver" in window) {
    const navLinks = [...nav.querySelectorAll('a[href^="#"]')];
    const navSections = navLinks
      .map((link) => document.querySelector(link.getAttribute("href")))
      .filter(Boolean);
    const navObserver = new IntersectionObserver(
      (entries) => {
        const active = entries
          .filter((entry) => entry.isIntersecting)
          .sort((first, second) => first.boundingClientRect.top - second.boundingClientRect.top)[0];
        if (!active) return;
        navLinks.forEach((link) => {
          if (link.getAttribute("href") === `#${active.target.id}`) {
            link.setAttribute("aria-current", "location");
          } else {
            link.removeAttribute("aria-current");
          }
        });
      },
      { rootMargin: "-34% 0px -56% 0px" },
    );
    navSections.forEach((section) => navObserver.observe(section));
  }

  const revealItems = document.querySelectorAll(
    ".story-intro-grid, .story-rule, .principles-head, .principle-card, .cost-layout, .specs-head, .spec-item, .enquire-layout, .closing h2",
  );

  if ("IntersectionObserver" in window && !prefersReducedMotion.matches) {
    const revealObserver = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        });
      },
      { threshold: 0.12 },
    );

    revealItems.forEach((item) => {
      item.classList.add("reveal");
      revealObserver.observe(item);
    });
  }

  const chapterData = [
    {
      step: "01",
      title: "A closer look<br><em>at the concept.</em>",
      description: "Scroll through the supplied 150-frame sequence. It reveals visible body panels, glazing, doors, seating and wheels; it does not confirm final construction.",
    },
    {
      step: "02",
      title: "Outside<br><em>and in.</em>",
      description: "Follow the visible exterior panels and cabin elements as they separate in this concept visualization.",
    },
    {
      step: "03",
      title: "A study in<br><em>components.</em>",
      description: "The sequence shows visual elements only. Materials, construction and final component specifications are not confirmed.",
    },
    {
      step: "04",
      title: "A concept,<br><em>still unfolding.</em>",
      description: "Explore the supplied concept sequence. Engineering validation and production status have not been announced.",
    },
  ];

  const showSequenceFallback = () => {
    if (!sequenceFallback || !canvas) return;
    canvas.hidden = true;
    sequenceFallback.hidden = false;
  };

  if (sequence && canvas && context) {
    const images = Array(frameCount).fill(null);
    let currentFrame = 0;
    let targetFrame = 0;
    let scrollProgress = 0;
    let raf = 0;
    let lastAnimationTime = 0;
    let lastDrawnFrame = -1;
    let lastChapter = -1;
    let lastProgressUpdate = -1;
    let isInView = true;
    let canvasWidth = 0;
    let canvasHeight = 0;
    let initialFramesPending = 12;
    let initialFramesLoaded = 0;
    const sequenceCopy = sequence.querySelector(".sequence-copy");
    const frameLabel = sequence.querySelector(".sequence-frame b");
    const progressFill = sequence.querySelector(".sequence-progress span");
    const progressText = sequence.querySelector(".sequence-percent");
    const progressTrack = sequence.querySelector('[role="progressbar"]');

    const getDpr = () => Math.min(window.devicePixelRatio || 1, 2);

    const resizeCanvas = () => {
      const bounds = sequence.getBoundingClientRect();
      canvasWidth = Math.max(1, Math.round(window.innerWidth * getDpr()));
      canvasHeight = Math.max(1, Math.round(window.innerHeight * getDpr()));
      if (canvas.width !== canvasWidth || canvas.height !== canvasHeight) {
        canvas.width = canvasWidth;
        canvas.height = canvasHeight;
      }
      canvas.style.width = `${window.innerWidth}px`;
      canvas.style.height = `${window.innerHeight}px`;
      updateProgress(bounds);
      drawFrame(true);
    };

    const updateProgress = (knownBounds) => {
      const bounds = knownBounds || sequence.getBoundingClientRect();
      const scrollableDistance = Math.max(1, sequence.offsetHeight - window.innerHeight);
      scrollProgress = Math.max(0, Math.min(1, -bounds.top / scrollableDistance));
      targetFrame = scrollProgress * (frameCount - 1);
      const targetIndex = Math.round(targetFrame);
      for (let offset = -2; offset <= 2; offset += 1) loadFrame(targetIndex + offset);
      if (Math.abs(scrollProgress - lastProgressUpdate) > 0.002) {
        lastProgressUpdate = scrollProgress;
        const percent = Math.round(scrollProgress * 100);
        if (progressFill) progressFill.style.width = `${percent}%`;
        if (progressText) progressText.textContent = `${String(percent).padStart(2, "0")}%`;
        if (progressTrack) progressTrack.setAttribute("aria-valuenow", String(percent));
        if (frameLabel) frameLabel.textContent = String(Math.round(targetFrame) + 1).padStart(3, "0");
      }
      updateChapter();
      requestDraw();
    };

    const updateChapter = () => {
      const chapterIndex = Math.min(
        chapterData.length - 1,
        Math.floor(scrollProgress * chapterData.length),
      );
      if (chapterIndex === lastChapter || !sequenceCopy) return;
      lastChapter = chapterIndex;
      const chapter = chapterData[chapterIndex];
      const step = document.createElement("span");
      step.className = "sequence-step";
      step.append(
        document.createTextNode(`${chapter.step} `),
        document.createElement("i"),
        document.createTextNode(" 04"),
      );
      const title = document.createElement("h2");
      title.textContent = chapter.title;
      const description = document.createElement("p");
      description.textContent = chapter.description;
      sequenceCopy.replaceChildren(step, title, description);
    };

    const findNearestLoadedFrame = (index) => {
      if (images[index]?.complete && images[index].naturalWidth) return index;
      for (let distance = 1; distance < frameCount; distance += 1) {
        const before = index - distance;
        const after = index + distance;
        if (before >= 0 && images[before]?.complete && images[before].naturalWidth) return before;
        if (after < frameCount && images[after]?.complete && images[after].naturalWidth) return after;
      }
      return -1;
    };

    const drawFrame = (force = false) => {
      if (!context || !canvasWidth || !canvasHeight) return;
      const desiredFrame = Math.round(currentFrame);
      const imageIndex = findNearestLoadedFrame(desiredFrame);
      if (imageIndex < 0) {
        context.fillStyle = getComputedStyle(sequence).backgroundColor;
        context.fillRect(0, 0, canvasWidth, canvasHeight);
        return;
      }
      if (!force && imageIndex === lastDrawnFrame) return;
      context.fillStyle = getComputedStyle(sequence).backgroundColor;
      context.fillRect(0, 0, canvasWidth, canvasHeight);
      const image = images[imageIndex];
      const imageRatio = image.naturalWidth / image.naturalHeight;
      const viewportRatio = canvasWidth / canvasHeight;
      const isNarrow = window.innerWidth <= 820;
      let drawWidth;
      let drawHeight;
      let offsetX;
      let offsetY;

      if (isNarrow && viewportRatio < imageRatio) {
        drawWidth = canvasWidth;
        drawHeight = drawWidth / imageRatio;
        offsetX = 0;
        offsetY = (canvasHeight - drawHeight) / 2;
      } else {
        const scale = Math.max(canvasWidth / image.naturalWidth, canvasHeight / image.naturalHeight);
        drawWidth = image.naturalWidth * scale;
        drawHeight = image.naturalHeight * scale;
        offsetX = (canvasWidth - drawWidth) / 2;
        offsetY = (canvasHeight - drawHeight) / 2;
      }

      context.drawImage(image, offsetX, offsetY, drawWidth, drawHeight);
      lastDrawnFrame = imageIndex;
    };

    const animate = (time) => {
      raf = 0;
      if (!isInView) return;
      const difference = targetFrame - currentFrame;
      if (prefersReducedMotion.matches) {
        currentFrame = targetFrame;
      } else if (Math.abs(difference) > 0.025) {
        const elapsed = lastAnimationTime ? Math.min(48, time - lastAnimationTime) : 16;
        const easing = 1 - Math.exp(-elapsed / 75);
        currentFrame += difference * easing;
      } else {
        currentFrame = targetFrame;
      }
      lastAnimationTime = time;
      drawFrame();
      if (Math.abs(targetFrame - currentFrame) > 0.025) requestDraw();
    };

    const requestDraw = () => {
      if (!raf && isInView) raf = window.requestAnimationFrame(animate);
    };

    const loadFrame = (index) => {
      if (index < 0 || index >= frameCount || images[index]) return;
      const image = new Image();
      image.decoding = "async";
      image.src = framePath(index + 1);
      image.onload = () => {
        if (index < 12) {
          initialFramesPending -= 1;
          initialFramesLoaded += 1;
        }
        if (sequenceFallback) sequenceFallback.hidden = true;
        canvas.hidden = false;
        if (index === Math.round(targetFrame) || lastDrawnFrame < 0) requestDraw();
      };
      image.onerror = () => {
        if (index >= 12) return;
        initialFramesPending -= 1;
        if (initialFramesPending === 0 && initialFramesLoaded === 0) showSequenceFallback();
      };
      images[index] = image;
    };

    const loadInitialFrames = () => {
      for (let index = 0; index < 12; index += 1) loadFrame(index);
    };

    const preloadRemainingFrames = () => {
      let nextIndex = 12;
      const preloadChunk = (deadline) => {
        let loaded = 0;
        while (
          nextIndex < frameCount &&
          loaded < 8 &&
          (!deadline || deadline.timeRemaining() > 5 || deadline.didTimeout)
        ) {
          loadFrame(nextIndex);
          nextIndex += 1;
          loaded += 1;
        }
        if (nextIndex < frameCount) scheduleChunk(preloadChunk);
      };
      scheduleChunk(preloadChunk);
    };

    const scheduleChunk = (callback) => {
      if ("requestIdleCallback" in window) {
        window.requestIdleCallback(callback, { timeout: 1200 });
      } else {
        window.setTimeout(() => callback(null), 140);
      }
    };

    if ("IntersectionObserver" in window) {
      const visibilityObserver = new IntersectionObserver(
        ([entry]) => {
          isInView = entry.isIntersecting;
          if (isInView) requestDraw();
          else if (raf) {
            window.cancelAnimationFrame(raf);
            raf = 0;
          }
          if (!isInView) lastAnimationTime = 0;
        },
        { rootMargin: "100px 0px" },
      );
      visibilityObserver.observe(sequence);
    }
    window.addEventListener("scroll", () => updateProgress(), { passive: true });
    window.addEventListener("resize", resizeCanvas, { passive: true });
    window.addEventListener("orientationchange", resizeCanvas, { passive: true });
    loadInitialFrames();
    resizeCanvas();
    preloadRemainingFrames();
  } else if (sequence && canvas) {
    showSequenceFallback();
  }

  const gallery = [...document.querySelectorAll(".gallery-item")];
  const galleryDialog = document.querySelector(".gallery-dialog");

  if (gallery.length && galleryDialog?.showModal) {
    const dialogImage = galleryDialog.querySelector("figure img");
    const dialogCaption = galleryDialog.querySelector("figcaption");
    const closeButton = galleryDialog.querySelector(".gallery-close");
    let activeImage = 0;
    let pointerStartX = null;

    const showGalleryImage = (index) => {
      activeImage = (index + gallery.length) % gallery.length;
      const thumbnail = gallery[activeImage].querySelector("img");
      const caption = gallery[activeImage].querySelector("span");
      dialogImage.src = thumbnail.currentSrc || thumbnail.src;
      dialogImage.alt = thumbnail.alt;
      dialogCaption.textContent = caption.textContent;
    };

    gallery.forEach((item, index) => {
      item.addEventListener("click", () => {
        showGalleryImage(index);
        galleryDialog.showModal();
        closeButton.focus();
      });
    });

    galleryDialog.querySelector(".gallery-previous").addEventListener("click", () => {
      showGalleryImage(activeImage - 1);
    });
    galleryDialog.querySelector(".gallery-next").addEventListener("click", () => {
      showGalleryImage(activeImage + 1);
    });
    closeButton.addEventListener("click", () => galleryDialog.close());
    galleryDialog.addEventListener("click", (event) => {
      if (event.target === galleryDialog) galleryDialog.close();
    });
    galleryDialog.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") showGalleryImage(activeImage - 1);
      if (event.key === "ArrowRight") showGalleryImage(activeImage + 1);
    });

    galleryDialog.addEventListener("pointerdown", (event) => {
      if (event.pointerType === "touch") pointerStartX = event.clientX;
    });
    galleryDialog.addEventListener("pointerup", (event) => {
      if (pointerStartX === null) return;
      const swipeDistance = event.clientX - pointerStartX;
      pointerStartX = null;
      if (Math.abs(swipeDistance) < 45) return;
      showGalleryImage(activeImage + (swipeDistance < 0 ? 1 : -1));
    });
    galleryDialog.addEventListener("pointercancel", () => {
      pointerStartX = null;
    });
  }

  const suspensionButtons = [...document.querySelectorAll("[data-suspension-state]")];
  const suspensionDiagram = document.querySelector(".principle-diagram");
  const movementTitle = document.querySelector(".movement-title");
  const movementCopy = document.querySelector(".movement-copy");
  const movementDescriptions = {
    compression: {
      title: "Compression",
      description:
        "A road disturbance pushes the wheel and suspension toward the vehicle body. A conventional damper resists the motion and dissipates energy, primarily as heat.",
    },
    rebound: {
      title: "Rebound",
      description:
        "After compression, the spring moves the suspension back toward its resting position. Damping controls this return and helps limit continued oscillation.",
    },
    recovery: {
      title: "Potential energy path",
      description:
        "A regenerative mechanism may be designed to convert part of suspension movement into recoverable energy. The amount depends on the mechanism and operating conditions.",
    },
  };

  if (suspensionDiagram && movementTitle && movementCopy) {
    suspensionButtons.forEach((button) => {
      button.addEventListener("click", () => {
        const state = button.dataset.suspensionState;
        const description = movementDescriptions[state];
        if (!description) return;
        suspensionDiagram.dataset.state = state;
        movementTitle.textContent = description.title;
        movementCopy.textContent = description.description;
        suspensionButtons.forEach((option) => {
          option.setAttribute("aria-pressed", String(option === button));
        });
      });
    });
  }

  const calculator = document.querySelector("#cost-calculator");
  if (calculator && window.WrenRunningCost) {
    const petrolOutput = document.querySelector("#petrol-result");
    const electricOutput = document.querySelector("#electric-result");
    const validationMessage = document.querySelector("#calculator-validation");
    const petrolBar = document.querySelector(".comparison-petrol");
    const electricBar = document.querySelector(".comparison-electric");
    const fields = [...calculator.querySelectorAll("input[name]")];
    const formatRupees = new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency: "INR",
      maximumFractionDigits: 0,
    });

    const updateCalculator = () => {
      const values = Object.fromEntries(fields.map((field) => [field.name, field.value]));
      const result = window.WrenRunningCost.calculateMonthlyCosts(values);
      fields.forEach((field) => {
        field.setAttribute("aria-invalid", String(Boolean(result.errors[field.name])));
      });

      if (!result.valid) {
        validationMessage.textContent = "Check the highlighted fields and use values within the ranges shown.";
        petrolOutput.textContent = "Check inputs";
        electricOutput.textContent = "Check inputs";
        petrolBar.style.width = "0%";
        electricBar.style.width = "0%";
        return;
      }

      validationMessage.textContent = "";
      petrolOutput.textContent = formatRupees.format(result.petrolCost);
      electricOutput.textContent =
        result.electricCost === null ? "Add your assumption" : formatRupees.format(result.electricCost);

      const highestCost = Math.max(result.petrolCost, result.electricCost || 0, 1);
      petrolBar.style.width = `${(result.petrolCost / highestCost) * 100}%`;
      electricBar.style.width =
        result.electricCost === null ? "0%" : `${(result.electricCost / highestCost) * 100}%`;
    };

    fields.forEach((field) => {
      field.addEventListener("input", updateCalculator);
      field.addEventListener("change", updateCalculator);
    });
    calculator.addEventListener("submit", (event) => {
      event.preventDefault();
      if (calculator.reportValidity()) updateCalculator();
    });
    updateCalculator();
  }

  const waitlistForm = document.querySelector("#waitlist-form");
  if (waitlistForm) {
    const submitButton = waitlistForm.querySelector('button[type="submit"]');
    const submitLabel = waitlistForm.querySelector("[data-waitlist-submit-label]");
    const status = waitlistForm.querySelector("#waitlist-status");
    const fieldNames = [
      "full_name",
      "email",
      "mobile",
      "city",
      "product_interest",
    ];
    const fieldErrors = {
      full_name: "Enter your full name.",
      email: "Enter a valid email address.",
      mobile: "Enter a valid mobile number or leave it blank.",
      city: "Enter your city.",
      product_interest: "Choose a product of interest.",
    };
    const errorIds = {
      full_name: "waitlist-name-error",
      email: "waitlist-email-error",
      mobile: "waitlist-mobile-error",
      city: "waitlist-city-error",
      product_interest: "waitlist-product-error",
    };
    let submitting = false;

    const errorElement = (name) => document.getElementById(errorIds[name]);

    const setFieldError = (name, message) => {
      const field = waitlistForm.elements.namedItem(name);
      const error = errorElement(name);
      if (!field || !error) return;
      error.textContent = message;
      field.setAttribute("aria-invalid", String(Boolean(message)));
    };

    const clearFieldErrors = () => {
      fieldNames.forEach((name) => setFieldError(name, ""));
    };

    const clientErrors = () => {
      const values = new FormData(waitlistForm);
      const errors = {};
      const name = String(values.get("full_name") || "").trim();
      const email = String(values.get("email") || "").trim();
      const mobile = String(values.get("mobile") || "").trim();
      const city = String(values.get("city") || "").trim();
      const product = String(values.get("product_interest") || "");
      const emailInput = waitlistForm.elements.namedItem("email");
      const mobilePattern = /^[+0-9().\-\s]{7,32}$/;

      if (name.length < 2 || name.length > 100) errors.full_name = fieldErrors.full_name;
      if (!emailInput.validity.valid || !email || email.length > 254) {
        errors.email = fieldErrors.email;
      }
      if (
        mobile &&
        (mobile.length > 32 || !mobilePattern.test(mobile) || (mobile.match(/[0-9]/g) || []).length < 7)
      ) {
        errors.mobile = fieldErrors.mobile;
      }
      if (city.length < 2 || city.length > 100) errors.city = fieldErrors.city;
      if (!["vehicle", "shock_absorber", "both"].includes(product)) {
        errors.product_interest = fieldErrors.product_interest;
      }
      return errors;
    };

    const showErrors = (errors) => {
      fieldNames.forEach((name) => setFieldError(name, errors[name] || ""));
      const firstInvalidName = fieldNames.find((name) => errors[name]);
      if (firstInvalidName) waitlistForm.elements.namedItem(firstInvalidName).focus();
    };

    waitlistForm.addEventListener("input", (event) => {
      const name = event.target.name;
      if (fieldNames.includes(name)) {
        setFieldError(name, "");
        if (status.textContent) status.textContent = "";
      }
    });
    waitlistForm.addEventListener("change", (event) => {
      const name = event.target.name;
      if (fieldNames.includes(name)) setFieldError(name, "");
    });

    waitlistForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (submitting) return;
      clearFieldErrors();
      status.textContent = "";

      const errors = clientErrors();
      if (Object.keys(errors).length) {
        showErrors(errors);
        status.textContent = "Please check the highlighted fields and try again.";
        return;
      }

      const values = new FormData(waitlistForm);
      const payload = {
        full_name: String(values.get("full_name")).trim(),
        email: String(values.get("email")).trim(),
        mobile: String(values.get("mobile") || "").trim(),
        city: String(values.get("city")).trim(),
        product_interest: String(values.get("product_interest")),
        updates_consent: values.get("updates_consent") === "on",
        website: String(values.get("website") || ""),
      };

      submitting = true;
      waitlistForm.dataset.state = "loading";
      submitButton.disabled = true;
      submitButton.setAttribute("aria-busy", "true");
      submitLabel.textContent = "Submitting...";

      try {
        const response = await fetch(waitlistForm.action, {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify(payload),
        });
        let result;
        try {
          result = await response.json();
        } catch {
          result = null;
        }

        if (!response.ok || result?.ok !== true) {
          if (result?.errors) showErrors(result.errors);
          status.textContent =
            result?.message || "We could not submit your request. Please try again shortly.";
          waitlistForm.dataset.state = "error";
          return;
        }

        waitlistForm.reset();
        clearFieldErrors();
        waitlistForm.dataset.state = "success";
        status.textContent = "Your waitlist registration has been received.";
      } catch {
        waitlistForm.dataset.state = "error";
        status.textContent =
          "The waitlist service could not be reached. Please check your connection and try again.";
      } finally {
        submitting = false;
        submitButton.disabled = false;
        submitButton.removeAttribute("aria-busy");
        submitLabel.textContent = "Join the Waitlist";
      }
    });
  }

  document.querySelectorAll("[data-enquiry-form]").forEach((form) => {
    const submitButton = form.querySelector('button[type="submit"]');
    const submitLabel = form.querySelector("[data-enquiry-submit-label]");
    const status = form.querySelector(".enquiry-status-message");
    const productField = form.elements.namedItem("product_interest");
    const categoryField = form.elements.namedItem("category");
    const companyField = form.querySelector("[data-company-field]");
    const defaultProduct = form.dataset.defaultProduct;
    const defaultCategory = form.dataset.defaultCategory;
    const fieldNames = [
      "full_name",
      "email",
      "mobile",
      "company",
      "product_interest",
      "category",
      "message",
      "privacy_consent",
    ];
    const errorIds = {
      full_name: form.id === "vehicle-enquiry-form" ? "vehicle-name-error" : "shock-name-error",
      email: form.id === "vehicle-enquiry-form" ? "vehicle-email-error" : "shock-email-error",
      mobile: form.id === "vehicle-enquiry-form" ? "vehicle-mobile-error" : "shock-mobile-error",
      company: form.id === "vehicle-enquiry-form" ? "vehicle-company-error" : "shock-company-error",
      product_interest:
        form.id === "vehicle-enquiry-form" ? "vehicle-product-error" : "shock-product-error",
      category:
        form.id === "vehicle-enquiry-form" ? "vehicle-category-error" : "shock-category-error",
      message:
        form.id === "vehicle-enquiry-form" ? "vehicle-message-error" : "shock-message-error",
      privacy_consent:
        form.id === "vehicle-enquiry-form" ? "vehicle-consent-error" : "shock-consent-error",
    };
    const messages = {
      full_name: "Enter your full name (2 to 100 characters).",
      email: "Enter a valid email address.",
      mobile: "Enter a valid mobile number or leave it blank.",
      company: "Company or organization must be 160 characters or fewer.",
      product_interest: "Choose a product of interest.",
      category: "Choose an enquiry category.",
      message: "Enter a message of 2 to 3,000 characters.",
      privacy_consent: "Please agree to the privacy notice.",
    };
    const businessCategories = new Set([
      "business_partnership",
      "manufacturer_collaboration",
      "research_development",
      "dealership_distribution",
    ]);
    let submitting = false;
    const storageKey = `wren:${form.id}:submission-key`;
    const newSubmissionKey = () => {
      if (window.crypto.randomUUID) return window.crypto.randomUUID();
      const bytes = new Uint8Array(16);
      window.crypto.getRandomValues(bytes);
      bytes[6] = (bytes[6] & 0x0f) | 0x40;
      bytes[8] = (bytes[8] & 0x3f) | 0x80;
      const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join("");
      return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    };
    let submissionKey = newSubmissionKey();
    try {
      const savedKey = sessionStorage.getItem(storageKey);
      if (savedKey) submissionKey = savedKey;
      else sessionStorage.setItem(storageKey, submissionKey);
    } catch {
      // The form remains usable when browser storage is unavailable.
    }

    productField.value = defaultProduct;
    categoryField.value = defaultCategory;

    const setFieldError = (name, message) => {
      const field = form.elements.namedItem(name);
      const error = document.getElementById(errorIds[name]);
      if (!field || !error) return;
      error.textContent = message;
      field.setAttribute("aria-invalid", String(Boolean(message)));
    };

    const clearErrors = () => fieldNames.forEach((name) => setFieldError(name, ""));

    const updateConditionalFields = () => {
      const showCompany = businessCategories.has(categoryField.value);
      companyField.hidden = !showCompany;
      if (!showCompany) {
        form.elements.namedItem("company").value = "";
        setFieldError("company", "");
      }
      if (categoryField.value === "electric_vehicle") productField.value = "vehicle";
      if (categoryField.value === "regenerative_shock_absorber") {
        productField.value = "shock_absorber";
      }
    };

    const clientErrors = () => {
      const values = new FormData(form);
      const errors = {};
      const name = String(values.get("full_name") || "").trim();
      const email = String(values.get("email") || "").trim();
      const mobile = String(values.get("mobile") || "").trim();
      const company = String(values.get("company") || "").trim();
      const message = String(values.get("message") || "").trim();
      const emailInput = form.elements.namedItem("email");
      const mobilePattern = /^[+0-9().\-\s]{7,32}$/;

      if (name.length < 2 || name.length > 100) errors.full_name = messages.full_name;
      if (!emailInput.validity.valid || !email || email.length > 254) {
        errors.email = messages.email;
      }
      if (
        mobile &&
        (mobile.length > 32 || !mobilePattern.test(mobile) || (mobile.match(/[0-9]/g) || []).length < 7)
      ) {
        errors.mobile = messages.mobile;
      }
      if (company.length > 160) errors.company = messages.company;
      if (!["vehicle", "shock_absorber", "both"].includes(productField.value)) {
        errors.product_interest = messages.product_interest;
      }
      if (!categoryField.value) errors.category = messages.category;
      if (message.length < 2 || message.length > 3000) errors.message = messages.message;
      if (!form.elements.namedItem("privacy_consent").checked) {
        errors.privacy_consent = messages.privacy_consent;
      }
      return errors;
    };

    const showErrors = (errors) => {
      fieldNames.forEach((name) => setFieldError(name, errors[name] || ""));
      const firstInvalidName = fieldNames.find((name) => errors[name]);
      if (firstInvalidName) form.elements.namedItem(firstInvalidName).focus();
    };

    const refreshSubmissionKey = () => {
      submissionKey = newSubmissionKey();
      try {
        sessionStorage.setItem(storageKey, submissionKey);
      } catch {
        // The next submission can still use an in-memory key.
      }
    };

    form.addEventListener("input", (event) => {
      if (fieldNames.includes(event.target.name)) setFieldError(event.target.name, "");
    });

    form.addEventListener("change", (event) => {
      if (event.target.name === "category") updateConditionalFields();
      if (fieldNames.includes(event.target.name)) setFieldError(event.target.name, "");
    });

    updateConditionalFields();

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (submitting) return;
      clearErrors();
      status.textContent = "";

      const errors = clientErrors();
      if (Object.keys(errors).length) {
        showErrors(errors);
        status.textContent = "Please check the highlighted fields and try again.";
        form.dataset.state = "error";
        return;
      }

      const values = new FormData(form);
      const payload = {
        full_name: String(values.get("full_name")).trim(),
        email: String(values.get("email")).trim(),
        mobile: String(values.get("mobile") || "").trim(),
        company: String(values.get("company") || "").trim(),
        product_interest: String(values.get("product_interest")),
        category: String(values.get("category")),
        message: String(values.get("message")).trim(),
        privacy_consent: values.get("privacy_consent") === "on",
        submission_key: submissionKey,
        website: String(values.get("website") || ""),
      };

      submitting = true;
      form.dataset.state = "loading";
      submitButton.disabled = true;
      submitButton.setAttribute("aria-busy", "true");
      submitLabel.textContent = "Sending...";

      try {
        const response = await fetch(form.action, {
          method: "POST",
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify(payload),
        });
        let result;
        try {
          result = await response.json();
        } catch {
          result = null;
        }

        if (!response.ok || result?.ok !== true || !result.reference || !result.created_at) {
          if (result?.errors) showErrors(result.errors);
          status.textContent =
            result?.message || "We could not send your enquiry. Please try again shortly.";
          form.dataset.state = "error";
          return;
        }

        form.reset();
        productField.value = defaultProduct;
        categoryField.value = defaultCategory;
        updateConditionalFields();
        clearErrors();
        form.dataset.state = "success";
        status.textContent = `Your enquiry is stored. Reference: ${result.reference}.`;
        refreshSubmissionKey();
      } catch {
        form.dataset.state = "error";
        status.textContent =
          "The enquiry service could not be reached. Your details have not been confirmed as stored. Please retry.";
      } finally {
        submitting = false;
        submitButton.disabled = false;
        submitButton.removeAttribute("aria-busy");
        submitLabel.textContent = "Send enquiry";
      }
    });
  });

  const year = document.querySelector("#current-year");
  if (year) year.textContent = String(new Date().getFullYear());
})();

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
  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const numberFormat = new Intl.NumberFormat("en-IN", {
    maximumFractionDigits: 0,
  });

  if (header) {
    const updateHeader = () => {
      header.classList.toggle("is-scrolled", window.scrollY > 24);
    };
    updateHeader();
    window.addEventListener("scroll", updateHeader, { passive: true });
  }

  if (menuToggle && nav) {
    const setMenuOpen = (open) => {
      menuToggle.setAttribute("aria-expanded", String(open));
      menuToggle.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
      nav.classList.toggle("is-open", open);
      document.body.classList.toggle("menu-open", open);
    };

    menuToggle.addEventListener("click", () => {
      setMenuOpen(menuToggle.getAttribute("aria-expanded") !== "true");
    });

    nav.addEventListener("click", (event) => {
      if (event.target.closest("a")) setMenuOpen(false);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") setMenuOpen(false);
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth > 680) setMenuOpen(false);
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
      title: "A new way<br><em>to move.</em>",
      description: "Follow the form as it opens up. A different view of an idea built for everyday movement.",
    },
    {
      step: "02",
      title: "Designed for<br><em>the city.</em>",
      description: "A closer look at Nivasa's compact form and the idea behind it.",
    },
    {
      step: "03",
      title: "A closer look<br><em>inside out.</em>",
      description: "Follow the supplied sequence as the concept comes apart. Product details remain to be confirmed.",
    },
    {
      step: "04",
      title: "Everyday<br><em>electric mobility.</em>",
      description: "An early look at Nivasa Mobility. Stay in the loop for confirmed product information.",
    },
  ];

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
      sequenceCopy.innerHTML =
        `<span class="sequence-step">${chapterData[chapterIndex].step} <i></i> 04</span>` +
        `<h2>${chapterData[chapterIndex].title}</h2>` +
        `<p>${chapterData[chapterIndex].description}</p>`;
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
      if (imageIndex < 0) return;
      if (!force && imageIndex === lastDrawnFrame) return;
      const image = images[imageIndex];
      const imageRatio = image.naturalWidth / image.naturalHeight;
      const viewportRatio = canvasWidth / canvasHeight;
      const isNarrow = window.innerWidth <= 680;
      let drawWidth;
      let drawHeight;
      let offsetX;
      let offsetY;

      if (isNarrow && viewportRatio < imageRatio) {
        drawHeight = canvasHeight;
        drawWidth = drawHeight * imageRatio;
        offsetX = (canvasWidth - drawWidth) / 2;
        offsetY = 0;
      } else {
        const scale = Math.max(canvasWidth / image.naturalWidth, canvasHeight / image.naturalHeight);
        drawWidth = image.naturalWidth * scale;
        drawHeight = image.naturalHeight * scale;
        offsetX = (canvasWidth - drawWidth) / 2;
        offsetY = (canvasHeight - drawHeight) / 2;
      }

      context.clearRect(0, 0, canvasWidth, canvasHeight);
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
        if (index === Math.round(targetFrame) || lastDrawnFrame < 0) requestDraw();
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
  }

  const calculator = document.querySelector("#cost-calculator");
  if (calculator) {
    const petrolOutput = document.querySelector("#petrol-result");
    const electricOutput = document.querySelector("#electric-result");
    const message = document.querySelector("#calculator-message");
    const petrolBar = document.querySelector(".comparison-petrol");
    const electricBar = document.querySelector(".comparison-electric");
    const readValue = (fieldName) => Number(calculator.elements.namedItem(fieldName).value);
    const formatRupees = (amount) => `₹${numberFormat.format(Math.round(amount))}`;

    const updateCalculator = () => {
      const dailyDistance = readValue("distance");
      const daysPerMonth = readValue("days");
      const petrolPrice = readValue("petrolPrice");
      const electricityPrice = readValue("electricityPrice");
      const twoWheelerMileage = readValue("twoWheelerMileage");
      const evConsumption = readValue("evConsumption");
      const monthlyKm = dailyDistance * daysPerMonth;
      const petrolCost =
        monthlyKm > 0 && twoWheelerMileage > 0 ? (monthlyKm / twoWheelerMileage) * petrolPrice : 0;
      const electricCost =
        monthlyKm > 0 && evConsumption > 0
          ? (monthlyKm * evConsumption * electricityPrice) / 100
          : null;

      if (petrolOutput) petrolOutput.textContent = petrolCost > 0 ? formatRupees(petrolCost) : "—";
      if (electricOutput) {
        electricOutput.textContent = electricCost === null ? "Add energy use" : formatRupees(electricCost);
      }
      if (message) {
        message.textContent =
          electricCost === null
            ? "Enter a confirmed Nivasa energy-use figure to calculate the electric estimate."
            : "Illustrative energy-only estimate. Actual costs vary by route, driving style and local tariff.";
      }

      const highestCost = Math.max(petrolCost, electricCost || 0, 1);
      if (petrolBar) petrolBar.style.width = `${(petrolCost / highestCost) * 100}%`;
      if (electricBar) {
        electricBar.style.width = electricCost === null ? "0%" : `${(electricCost / highestCost) * 100}%`;
      }
    };

    calculator.addEventListener("input", updateCalculator);
    updateCalculator();
  }

  const enquiryForm = document.querySelector("#enquiry-form");
  if (enquiryForm) {
    const message = document.querySelector("#form-message");
    enquiryForm.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!message) return;
      message.classList.remove("is-error", "is-ready");

      if (!enquiryForm.reportValidity()) {
        message.textContent = "Please complete each field with valid details.";
        message.classList.add("is-error");
        return;
      }

      const phone = enquiryForm.elements.namedItem("phone").value.trim();
      const digits = phone.replace(/\D/g, "");
      if (digits.length < 8 || digits.length > 15) {
        message.textContent = "Enter a mobile number with 8 to 15 digits.";
        message.classList.add("is-error");
        enquiryForm.elements.namedItem("phone").focus();
        return;
      }

      message.textContent =
        "Your details are valid, but this preview has no enquiry connection. Nothing was sent or stored.";
      message.classList.add("is-ready");
    });
  }

  const year = document.querySelector("#current-year");
  if (year) year.textContent = String(new Date().getFullYear());
})();
